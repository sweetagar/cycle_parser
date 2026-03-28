#!/usr/bin/env python3
"""
Cycle Trading Data Parser GUI for MT4 EA HTML Reports
GUI version with real-time progress, auto-complate and recent file path.
Now using the high-performance, memory-efficient parser
"""
# pyinstaller --onefile --add-data "cycle_parser.ico;." --icon=cycle_parser.ico -w --name=cycle_parser.exe cycle_parser_gui.py

import tkinter as tk
from tkinter import ttk, filedialog, scrolledtext
import threading
import queue
import os
import sys
from datetime import datetime
import pandas as pd
import glob
import fnmatch
from pathlib import Path
import configparser # Added for config file handling
from cycle_parser import CycleAwareTradingDataParser

# Application Version
APP_VERSION = "V0.83"

def resource_path(relative_path):
    """ Get absolute path to resource, works for dev and for PyInstaller """
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

class TradingDataParserGUI:
    def __init__(self, root):
        self.root = root
        self.root.title(f"Cycle Trade Data Parser {APP_VERSION}")
        self.root.geometry("800x960")
        self.root.minsize(600, 800)
        icon_path = resource_path('cycle_parser.ico')
        if os.path.exists(icon_path):
            root.iconbitmap(icon_path)
        
        self.progress_queue = queue.Queue()
        self.parser = None
        self.current_file = None
        self.processing = False
        
        self.config_file_path = self._get_config_file_path() # Added for config file
        
        self.setup_ui()
        self.progress_timer_id = None
        self.check_progress_queue()
        self.root.after(100, self.set_initial_focus)
        self.load_config() # Load config after UI setup

    def _get_config_file_path(self):
        """Determines the path for the configuration file in the user's home directory."""
        return Path.home() / ".cycle_parser.ini"

    def load_config(self):
        """Loads configuration settings from the config file."""
        config = configparser.ConfigParser()
        if self.config_file_path.exists():
            config.read(self.config_file_path)
            if 'Settings' in config:
                settings = config['Settings']
                # Load last file path
                if 'last_file_path' in settings:
                    last_path = settings['last_file_path']
                    if os.path.exists(last_path):
                        self.file_var.set(last_path)
                        self.set_status(f"Loaded last file: {os.path.basename(last_path)}")
                        self.on_file_path_change()
                    else:
                        self.set_status(f"Last file not found: {os.path.basename(last_path)}")
                else:
                    self.set_status("No previous file path found in config.")

                # Load output directory (moved before use_source_dir)
                if 'output_dir' in settings:
                    self.output_dir_var.set(settings['output_dir'])
                
                # Load use_source_dir checkbox state with error handling
                try:
                    if 'use_source_dir' in settings:
                        self.use_source_dir_var.set(settings.getboolean('use_source_dir'))
                except ValueError:
                    self.use_source_dir_var.set(True) # Default to True on error
                    self.set_status(self.get_status() + " (Invalid 'use_source_dir' in config, defaulted to True)")
                
                self.toggle_output_dir() # Update UI based on loaded settings
        else:
            self.set_status("No config file found. Ready to process files.")

    def save_config(self):
        """Saves current configuration settings to the config file."""
        config = configparser.ConfigParser()
        config['Settings'] = {}
        
        # Save last file path
        if self.current_file:
            config['Settings']['last_file_path'] = self.current_file
        
        # Save output directory
        config['Settings']['output_dir'] = self.output_dir_var.get()

        # Save use_source_dir checkbox state (moved to last)
        config['Settings']['use_source_dir'] = str(self.use_source_dir_var.get())
        
        try:
            with open(self.config_file_path, 'w') as configfile:
                config.write(configfile)
            self.set_status(self.get_status() + f" (Config saved to ~/{self.config_file_path.name})")
        except Exception as e:
            self.set_status(self.get_status() + f" (Config save FAILED: {e})")

    def setup_ui(self,):
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(1, weight=1)
        main_frame.rowconfigure(2, weight=1)
        self.setup_file_selection(main_frame)
        self.setup_progress_section(main_frame)
        self.setup_results_section(main_frame)
        self.setup_status_bar(main_frame)
    
    def setup_file_selection(self, parent):
        file_frame = ttk.LabelFrame(parent, text="Configuration", padding="10")
        file_frame.grid(row=0, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(0, 10))
        file_frame.columnconfigure(1, weight=1)
        
        ttk.Label(file_frame, text="HTML File:").grid(row=0, column=0, sticky=tk.W, padx=(0, 10), pady=(0, 5))
        self.file_var = tk.StringVar()
        self.file_entry = ttk.Entry(file_frame, textvariable=self.file_var)
        self.file_entry.grid(row=0, column=1, sticky=(tk.W, tk.E), padx=(0, 10), pady=(0, 5))
        self.file_var.trace_add('write', self.on_file_path_change)
        self.file_entry.bind('<Return>', self.on_enter_key_pressed)
        self.file_entry.bind('<Tab>', self.on_tab_autocomplete)
        self.file_entry.bind('<KeyRelease>', self.on_key_release)
        self.file_entry.bind('<FocusOut>', self.hide_autocomplete)
        self.file_entry.bind('<Escape>', self.on_escape_key)
        
        self.autocomplete_window = None
        self.autocomplete_listbox = None
        self.autocomplete_matches = []
        self.autocomplete_visible = False
        self.folder_cache = {}
        self.cache_max_folders = 10
        
        self.browse_btn = ttk.Button(file_frame, text="Browse...", command=self.browse_file)
        self.browse_btn.grid(row=0, column=2, pady=(0, 5))
        
        ttk.Label(file_frame, text="Output Dir:").grid(row=1, column=0, sticky=tk.W, padx=(0, 10), pady=(0, 5))
        self.output_dir_var = tk.StringVar()
        self.output_dir_entry = ttk.Entry(file_frame, textvariable=self.output_dir_var)
        self.output_dir_entry.grid(row=1, column=1, sticky=(tk.W, tk.E), padx=(0, 10), pady=(0, 5))
        self.output_dir_browse_btn = ttk.Button(file_frame, text="Browse...", command=self.browse_output_dir)
        self.output_dir_browse_btn.grid(row=1, column=2, pady=(0, 5))
        
        self.use_source_dir_var = tk.BooleanVar(value=True)
        self.use_source_dir_check = ttk.Checkbutton(file_frame, text="Use source file\'s directory for output", variable=self.use_source_dir_var, command=self.toggle_output_dir)
        self.use_source_dir_check.grid(row=2, column=1, sticky=tk.W, pady=(5, 5))
        
        self.process_btn = ttk.Button(file_frame, text="Process File", command=self.process_file, state="disabled", width=30)
        self.process_btn.grid(row=2, column=1, columnspan=2, sticky=tk.E, pady=(5, 5))
        self.toggle_output_dir()
    
    def setup_progress_section(self, parent):
        progress_frame = ttk.LabelFrame(parent, text="Processing Progress", padding="10")
        progress_frame.grid(row=1, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(0, 10))
        progress_frame.columnconfigure(0, weight=1)
        self.progress_var = tk.DoubleVar()
        self.progress_bar = ttk.Progressbar(progress_frame, variable=self.progress_var, mode='determinate', length=400)
        self.progress_bar.grid(row=0, column=0, sticky=(tk.W, tk.E), pady=(0, 5))
        self.progress_text = tk.StringVar(value="Ready to process files...")
        self.progress_label = ttk.Label(progress_frame, textvariable=self.progress_text)
        self.progress_label.grid(row=1, column=0, sticky=tk.W)
    
    def setup_results_section(self, parent):
        self.notebook = ttk.Notebook(parent)
        self.notebook.grid(row=2, column=0, columnspan=2, sticky=(tk.W, tk.E, tk.N, tk.S))
        self.setup_summary_tab()
        self.setup_buy_cycles_tab()
        self.setup_sell_cycles_tab()
        self.setup_all_trades_tab()
        self.setup_export_tab()
    
    def setup_summary_tab(self):
        summary_frame = ttk.Frame(self.notebook, padding="10")
        self.notebook.add(summary_frame, text="Summary")
        self.summary_text = scrolledtext.ScrolledText(summary_frame, wrap=tk.WORD, font=("Courier", 10), state="disabled")
        self.summary_text.pack(fill=tk.BOTH, expand=True)
    
    def setup_buy_cycles_tab(self):
        buy_frame = ttk.Frame(self.notebook, padding="10")
        self.notebook.add(buy_frame, text="Buy Cycles")
        columns = ("ID", "Type", "Start", "End", "Duration", "Trades", "Profit")
        self.buy_tree = ttk.Treeview(buy_frame, columns=columns, show="headings", height=15)
        for col in columns:
            self.buy_tree.heading(col, text=col)
            self.buy_tree.column(col, width=100)
        buy_v_scroll = ttk.Scrollbar(buy_frame, orient="vertical", command=self.buy_tree.yview)
        buy_h_scroll = ttk.Scrollbar(buy_frame, orient="horizontal", command=self.buy_tree.xview)
        self.buy_tree.configure(yscrollcommand=buy_v_scroll.set, xscrollcommand=buy_h_scroll.set)
        self.buy_tree.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        buy_v_scroll.grid(row=0, column=1, sticky=(tk.N, tk.S))
        buy_h_scroll.grid(row=1, column=0, sticky=(tk.W, tk.E))
        buy_frame.columnconfigure(0, weight=1)
        buy_frame.rowconfigure(0, weight=1)
    
    def setup_sell_cycles_tab(self):
        sell_frame = ttk.Frame(self.notebook, padding="10")
        self.notebook.add(sell_frame, text="Sell Cycles")
        columns = ("ID", "Type", "Start", "End", "Duration", "Trades", "Profit")
        self.sell_tree = ttk.Treeview(sell_frame, columns=columns, show="headings", height=15)
        for col in columns:
            self.sell_tree.heading(col, text=col)
            self.sell_tree.column(col, width=100)
        sell_v_scroll = ttk.Scrollbar(sell_frame, orient="vertical", command=self.sell_tree.yview)
        sell_h_scroll = ttk.Scrollbar(sell_frame, orient="horizontal", command=self.sell_tree.xview)
        self.sell_tree.configure(yscrollcommand=sell_v_scroll.set, xscrollcommand=sell_h_scroll.set)
        self.sell_tree.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        sell_v_scroll.grid(row=0, column=1, sticky=(tk.N, tk.S))
        sell_h_scroll.grid(row=1, column=0, sticky=(tk.W, tk.E))
        sell_frame.columnconfigure(0, weight=1)
        sell_frame.rowconfigure(0, weight=1)
    
    def setup_all_trades_tab(self):
        trades_frame = ttk.Frame(self.notebook, padding="10")
        self.notebook.add(trades_frame, text="All Trades")
        columns = ("Order ID", "Direction", "Open Time", "Close Time", "Duration", "Profit")
        self.trades_tree = ttk.Treeview(trades_frame, columns=columns, show="headings", height=15)
        for col in columns:
            self.trades_tree.heading(col, text=col)
            self.trades_tree.column(col, width=120)
        trades_v_scroll = ttk.Scrollbar(trades_frame, orient="vertical", command=self.trades_tree.yview)
        trades_h_scroll = ttk.Scrollbar(trades_frame, orient="horizontal", command=self.trades_tree.xview)
        self.trades_tree.configure(yscrollcommand=trades_v_scroll.set, xscrollcommand=trades_h_scroll.set)
        self.trades_tree.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        trades_v_scroll.grid(row=0, column=1, sticky=(tk.N, tk.S))
        trades_h_scroll.grid(row=1, column=0, sticky=(tk.W, tk.E))
        trades_frame.columnconfigure(0, weight=1)
        trades_frame.rowconfigure(0, weight=1)
    
    def setup_export_tab(self):
        export_frame = ttk.Frame(self.notebook, padding="10")
        self.notebook.add(export_frame, text="Export")
        csv_frame = ttk.LabelFrame(export_frame, text="Export Actions", padding="10")
        csv_frame.pack(fill=tk.X, pady=(0, 10))
        self.export_all_btn = ttk.Button(csv_frame, text="Export All Data (CSV)", command=self.export_all_csv, state="disabled")
        self.export_all_btn.pack(pady=5)
        self.export_summary_btn = ttk.Button(csv_frame, text="Export Summary Report (TXT)", command=self.export_summary_txt, state="disabled")
        self.export_summary_btn.pack(pady=5)
        self.export_status = tk.StringVar(value="Process a file first to enable export options")
        ttk.Label(export_frame, textvariable=self.export_status, foreground="gray").pack(pady=10)
    
    def setup_status_bar(self, parent):
        status_frame = ttk.Frame(parent, relief="sunken", borderwidth=1)
        status_frame.grid(row=3, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(10, 0))
        status_frame.columnconfigure(0, weight=1)
        self.status_var = tk.StringVar(value="Ready") # Keep for compatibility if needed elsewhere, but not for status_label
        self.status_label = tk.Text(status_frame, wrap=tk.WORD, height=2, relief=tk.FLAT, borderwidth=0, state="disabled")
        self.status_label.grid(row=0, column=0, sticky=(tk.W, tk.E), padx=5, pady=5)
        status_frame.rowconfigure(0, minsize=40)
        
        # Apply ttk theme styling to tk.Text
        style = ttk.Style(self.root)
        try:
            bg_color = style.lookup('TFrame', 'background')
            fg_color = style.lookup('TLabel', 'foreground')
            font_name = style.lookup('TLabel', 'font')
            self.status_label.config(background=bg_color, foreground=fg_color, font=font_name)
        except tk.TclError:
            # Fallback if style lookup fails
            self.status_label.config(background='SystemButtonFace', foreground='black', font=('TkDefaultFont', 10))

    def set_status(self, message):
        self.status_label.config(state="normal")
        self.status_label.delete(1.0, tk.END)
        self.status_label.insert(tk.END, message)
        self.status_label.config(state="disabled")

    def get_status(self):
        return self.status_label.get(1.0, tk.END).strip()

    def set_initial_focus(self):
        try:
            self.file_entry.focus_set()
            self.file_entry.icursor(tk.END)
            self.set_status("Ready - Enter file path or use Browse button")
        except Exception:
            pass
    
    def on_file_path_change(self, *args):
        file_path = self.file_var.get().strip()
        if file_path:
            self.current_file = file_path
            if file_path.lower().endswith(('.html', '.htm')):
                self.process_btn.config(state="normal")
                self.set_status(f"File path entered: {os.path.basename(file_path)}")
                self.update_output_dir_if_needed()
            else:
                self.process_btn.config(state="disabled")
                self.set_status("Please enter a valid HTML file path")
        else:
            self.current_file = None
            self.process_btn.config(state="disabled")
            self.set_status("Ready")

    def on_enter_key_pressed(self, event):
        if self.autocomplete_visible and self.has_highlighted_item():
            self.confirm_highlighted_selection()
            return 'break'
        if str(self.process_btn['state']) == 'normal':
            self.set_status("ENTER pressed - Processing file...")
            self.process_file()
        else:
            self.set_status("Please enter a valid HTML file path first")
        return 'break'

    def has_highlighted_item(self):
        if not self.autocomplete_listbox:
            return False
        return len(self.autocomplete_listbox.curselection()) > 0

    def confirm_highlighted_selection(self):
        if not self.autocomplete_listbox:
            return
        selection = self.autocomplete_listbox.curselection()
        if selection:
            selected_match = self.autocomplete_matches[selection[0]]
            self.file_var.set(selected_match)
            self.file_entry.icursor(tk.END)
            self.hide_autocomplete()
            self.on_file_path_change()
            self.set_status(f"Confirmed: {os.path.basename(selected_match)}")

    def on_escape_key(self, event):
        if self.autocomplete_visible:
            self.hide_autocomplete()
            self.set_status("Auto-complete cancelled")
        return 'break'

    def browse_output_dir(self):
        dir_path = filedialog.askdirectory(title="Select Output Directory")
        if dir_path:
            self.output_dir_var.set(dir_path)
            self.use_source_dir_var.set(False)
            self.toggle_output_dir()

    def toggle_output_dir(self):
        if self.use_source_dir_var.get():
            self.output_dir_entry.config(state="disabled")
            self.output_dir_browse_btn.config(state="disabled")
            self.update_output_dir_if_needed()
        else:
            self.output_dir_entry.config(state="normal")
            self.output_dir_browse_btn.config(state="normal")

    def update_output_dir_if_needed(self):
        if self.use_source_dir_var.get():
            file_path = self.file_var.get().strip() or self.current_file
            if file_path:
                source_dir = os.path.dirname(os.path.abspath(file_path))
                self.output_dir_var.set(source_dir)

    def browse_file(self):
        file_path = filedialog.askopenfilename(title="Select MT4 HTML Report", filetypes=[("HTML files", "*.html *.htm"), ("All files", "*.*")])
        if file_path:
            self.file_var.set(file_path)
            self.current_file = file_path
            self.process_btn.config(state="normal")
            self.set_status(f"File selected: {os.path.basename(file_path)}")
            self.update_output_dir_if_needed()
    
    def process_file(self):
        file_path = self.file_var.get().strip()
        if not file_path or self.processing:
            return
        self.current_file = file_path
        if not os.path.exists(self.current_file):
            self.status_var.set(f"ERROR: File does not exist: {self.current_file}")
            return
        
        self.processing = True
        self.process_btn.config(state="disabled")
        self.browse_btn.config(state="disabled")
        self.output_dir_browse_btn.config(state="disabled")
        self.use_source_dir_check.config(state="disabled")
        self.clear_results()
        
        thread = threading.Thread(target=self.process_file_thread, daemon=True)
        thread.start()
    
    def process_file_thread(self):
        """Process file in separate thread using streaming parser"""
        try:
            self.parser = CycleAwareTradingDataParser(self.current_file, APP_VERSION)
            
            self.progress_queue.put(("progress", 20, "Parsing HTML file (streaming)..."))
            # *** Use the new streaming parser method ***
            trades = self.parser.parse_html_streaming()
            
            self.progress_queue.put(("progress", 40, "Matching open and close trades..."))
            self.parser.match_trades()
            
            self.progress_queue.put(("progress", 60, "Identifying trade cycles..."))
            self.parser.identify_trade_cycles_by_direction()
            
            self.progress_queue.put(("progress", 80, "Generating statistics..."))
            stats = self.parser.generate_cycle_statistics()
            
            self.progress_queue.put(("progress", 100, "Processing complete!"))
            self.progress_queue.put(("complete", stats))
            
        except Exception as e:
            self.progress_queue.put(("error", str(e)))
    
    def check_progress_queue(self):
        try:
            while True:
                message_type, *data = self.progress_queue.get_nowait()
                if message_type == "progress":
                    progress, text = data
                    self.progress_var.set(progress)
                    self.progress_text.set(text)
                elif message_type == "complete":
                    self.on_processing_complete(data[0])
                elif message_type == "error":
                    self.on_processing_error(data[0])
        except queue.Empty:
            pass
        if self.root and self.root.winfo_exists():
            self.progress_timer_id = self.root.after(100, self.check_progress_queue)
    
    def on_processing_complete(self, stats):
        self.processing = False
        self.process_btn.config(state="normal")
        self.browse_btn.config(state="normal")
        self.use_source_dir_check.config(state="normal")
        self.toggle_output_dir()
        self.populate_results()
        self.export_all_btn.config(state="normal")
        self.export_summary_btn.config(state="normal")
        self.export_status.set("Export options are now available")
        self.set_status(f"COMPLETE: Processed {len(self.parser.closed_trades)} trades - Found {len(self.parser.buy_cycles)} buy and {len(self.parser.sell_cycles)} sell cycles")
        self.save_config() # Save config after processing
    
    def on_processing_error(self, error_msg):
        self.processing = False
        self.process_btn.config(state="normal")
        self.browse_btn.config(state="normal")
        self.use_source_dir_check.config(state="normal")
        self.toggle_output_dir()
        self.progress_var.set(0)
        self.progress_text.set("Error occurred during processing")
        self.set_status(f"PROCESSING ERROR: {error_msg}")
    
    def clear_results(self):
        self.summary_text.config(state="normal")
        self.summary_text.delete(1.0, tk.END)
        self.summary_text.config(state="disabled")
        for tree in [self.buy_tree, self.sell_tree, self.trades_tree]:
            for item in tree.get_children():
                tree.delete(item)
        self.progress_var.set(0)
        self.progress_text.set("Ready to process files...")
    
    def populate_results(self):
        if not self.parser:
            return
        self.populate_summary()
        self.populate_buy_cycles()
        self.populate_sell_cycles()
        self.populate_all_trades()
    
    def populate_summary(self):
        if not self.parser:
            return
        try:
            summary_content = self.parser.print_summary()
            self.summary_text.config(state="normal")
            self.summary_text.delete(1.0, tk.END)
            self.summary_text.insert(1.0, summary_content)
            self.summary_text.config(state="disabled")
        except Exception as e:
            error_msg = f"Error generating summary: {str(e)}"
            self.summary_text.config(state="normal")
            self.summary_text.delete(1.0, tk.END)
            self.summary_text.insert(1.0, error_msg)
            self.summary_text.config(state="disabled")
    
    def populate_buy_cycles(self):
        for cycle in self.parser.buy_cycles:
            values = (cycle['cycle_id'], cycle['type'], cycle['cycle_start_time'].strftime('%m-%d %H:%M'), cycle['cycle_end_time'].strftime('%m-%d %H:%M'), f"{cycle['duration_hours']:.1f}h", cycle['total_trades'], f"${cycle['total_profit']:.2f}")
            self.buy_tree.insert("", "end", values=values)
    
    def populate_sell_cycles(self):
        for cycle in self.parser.sell_cycles:
            values = (cycle['cycle_id'], cycle['type'], cycle['cycle_start_time'].strftime('%m-%d %H:%M'), cycle['cycle_end_time'].strftime('%m-%d %H:%M'), f"{cycle['duration_hours']:.1f}h", cycle['total_trades'], f"${cycle['total_profit']:.2f}")
            self.sell_tree.insert("", "end", values=values)
    
    def populate_all_trades(self):
        for trade in self.parser.closed_trades:
            values = (trade['order_id'], trade['trade_direction'].upper(), trade['open_time'].strftime('%m-%d %H:%M'), trade['close_time'].strftime('%m-%d %H:%M'), f"{trade['duration_hours']:.1f}h", f"${trade['profit']:.2f}" if trade['profit'] else "N/A")
            self.trades_tree.insert("", "end", values=values)
    
    def export_all_csv(self):
        if not self.parser:
            return
        output_dir = self.output_dir_var.get()
        if not output_dir:
            self.set_status("EXPORT ERROR: Output directory is not set")
            return
        try:
            os.makedirs(output_dir, exist_ok=True)
            base_name = os.path.splitext(os.path.basename(self.current_file))[0]
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            output_prefix = os.path.join(output_dir, f"{base_name}_{timestamp}")
            self.parser.export_cycle_data(output_prefix)
            self.set_status(f"EXPORT COMPLETE: CSV files exported to {output_dir}")
            self.save_config() # Save config after export
        except Exception as e:
            self.set_status(f"EXPORT ERROR: Failed to export CSV files - {str(e)}")
    
    def export_summary_txt(self):
        if not self.parser:
            return
        output_dir = self.output_dir_var.get()
        if not output_dir:
            self.set_status("EXPORT ERROR: Output directory is not set")
            return
        try:
            os.makedirs(output_dir, exist_ok=True)
            base_name = os.path.splitext(os.path.basename(self.current_file))[0]
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f"{base_name}_summary_{timestamp}.txt"
            output_file = os.path.join(output_dir, filename)
            summary_content = self.parser.print_summary()
            with open(output_file, 'w') as f:
                f.write(f"Trading Cycle Report\nGenerated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\nSource: {self.current_file}\n\n")
                f.write(summary_content)
            self.set_status(f"EXPORT COMPLETE: Summary report exported to {output_file}")
            self.save_config() # Save config after export
        except Exception as e:
            self.set_status(f"EXPORT ERROR: Failed to export summary - {str(e)}")

    def get_path_completions(self, partial_path):
        try:
            if not partial_path:
                folder, pattern, use_relative = os.getcwd(), "*", True
            else:
                if os.path.isabs(partial_path):
                    folder = os.path.dirname(partial_path) if not os.path.isdir(partial_path) else partial_path
                    pattern = os.path.basename(partial_path) + "*" if not os.path.isdir(partial_path) else "*"
                    use_relative = False
                else:
                    folder = os.path.dirname(os.path.abspath(partial_path)) if '/' in partial_path or '\\' in partial_path else os.getcwd()
                    pattern = os.path.basename(partial_path) + "*" if '/' in partial_path or '\\' in partial_path else partial_path + "*"
                    use_relative = True
            
            if not os.path.exists(folder):
                return []
            
            if folder in self.folder_cache:
                cached_files = self.folder_cache[folder]
                matches = [f for f in cached_files if fnmatch.fnmatch(os.path.basename(f), pattern)]
            else:
                if len(self.folder_cache) >= self.cache_max_folders:
                    del self.folder_cache[next(iter(self.folder_cache))]
                all_files = glob.glob(os.path.join(folder, "*"))
                self.folder_cache[folder] = all_files
                matches = [f for f in all_files if fnmatch.fnmatch(os.path.basename(f), pattern)]
            
            if use_relative and not os.path.isabs(partial_path):
                try:
                    matches = [os.path.relpath(match, os.getcwd()) for match in matches]
                except ValueError:
                    pass
            return self.format_and_sort_matches(matches)
        except Exception as e:
            self.status_var.set(f"Auto-complete error: {str(e)}")
            return []
    
    def format_and_sort_matches(self, matches):
        def sort_key(path):
            is_dir = os.path.isdir(path)
            is_html = path.lower().endswith(('.html', '.htm'))
            basename = os.path.basename(path).lower()
            if is_html: return (0, basename)
            elif is_dir: return (1, basename)
            else: return (2, basename)
        matches.sort(key=sort_key)
        return [(m + os.sep) if os.path.isdir(m) and not m.endswith(os.sep) else m for m in matches[:20]]
    
    def on_tab_autocomplete(self, event):
        if self.autocomplete_visible and self.has_highlighted_item():
            self.confirm_highlighted_selection()
            return 'break'
        matches = self.get_path_completions(self.file_var.get())
        if not matches:
            self.status_var.set("No matches found")
            return 'break'
        self.show_autocomplete_dropdown(matches)
        return 'break'
    
    def on_key_release(self, event):
        if event.keysym in ['Tab', 'Return', 'Up', 'Down', 'Left', 'Right', 'Escape']:
            return
        current_text = self.file_var.get()
        if len(current_text) < 2:
            self.hide_autocomplete()
            return
        matches = self.get_path_completions(current_text)
        if matches:
            self.show_autocomplete_dropdown(matches)
        else:
            self.hide_autocomplete()
    
    def show_autocomplete_dropdown(self, matches):
        self.autocomplete_matches = matches
        if self.autocomplete_window:
            self.autocomplete_window.destroy()
        self.autocomplete_window = tk.Toplevel(self.root)
        self.autocomplete_window.wm_overrideredirect(True)
        self.autocomplete_window.configure(relief='solid', borderwidth=1)
        x = self.file_entry.winfo_rootx()
        y = self.file_entry.winfo_rooty() + self.file_entry.winfo_height()
        self.autocomplete_window.geometry(f"+{x}+{y}")
        frame = ttk.Frame(self.autocomplete_window)
        frame.pack(fill=tk.BOTH, expand=True)
        self.autocomplete_listbox = tk.Listbox(frame, height=min(len(matches), 8), width=max(50, len(max(matches, key=len)) if matches else 50), font=('Courier', 10))
        scrollbar = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=self.autocomplete_listbox.yview)
        self.autocomplete_listbox.configure(yscrollcommand=scrollbar.set)
        self.autocomplete_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        for match in matches:
            self.autocomplete_listbox.insert(tk.END, self.format_match_display(match))
        self.autocomplete_listbox.bind('<Double-Button-1>', self.on_autocomplete_select)
        self.autocomplete_listbox.bind('<Return>', self.on_autocomplete_select)
        self.file_entry.bind('<Up>', self.on_autocomplete_up)
        self.file_entry.bind('<Down>', self.on_autocomplete_down)
        self.autocomplete_visible = True
        if matches:
            self.autocomplete_listbox.selection_set(0)
            self.autocomplete_listbox.activate(0)
        self.status_var.set(f"Found {len(matches)} matches - Use arrows, TAB/ENTER to confirm, ESC to cancel")
    
    def format_match_display(self, match):
        if os.path.isdir(match.rstrip(os.sep)): return f"[DIR]  {match}"
        elif match.lower().endswith(('.html', '.htm')): return f"[HTML] {match}"
        else: return f"[FILE] {match}"
    
    def on_autocomplete_up(self, event):
        if not self.autocomplete_visible or not self.autocomplete_listbox: return
        current = self.autocomplete_listbox.curselection()
        if current and current[0] > 0:
            self.autocomplete_listbox.selection_clear(current[0])
            self.autocomplete_listbox.selection_set(current[0] - 1)
            self.autocomplete_listbox.see(current[0] - 1)
        return 'break'
    
    def on_autocomplete_down(self, event):
        if not self.autocomplete_visible or not self.autocomplete_listbox: return
        current = self.autocomplete_listbox.curselection()
        if current and current[0] < self.autocomplete_listbox.size() - 1:
            self.autocomplete_listbox.selection_clear(current[0])
            self.autocomplete_listbox.selection_set(current[0] + 1)
            self.autocomplete_listbox.see(current[0] + 1)
        elif not current:
            self.autocomplete_listbox.selection_set(0)
        return 'break'
    
    def on_autocomplete_select(self, event):
        if not self.autocomplete_listbox: return
        selection = self.autocomplete_listbox.curselection()
        if selection:
            selected_match = self.autocomplete_matches[selection[0]]
            self.file_var.set(selected_match)
            self.file_entry.icursor(tk.END)
            self.hide_autocomplete()
            self.on_file_path_change()
            self.status_var.set(f"Selected: {os.path.basename(selected_match)}")
    
    def hide_autocomplete(self, event=None):
        if self.autocomplete_window:
            self.autocomplete_window.destroy()
            self.autocomplete_window = None
            self.autocomplete_listbox = None
        try:
            self.file_entry.unbind('<Up>')
            self.file_entry.unbind('<Down>')
        except: pass
        self.autocomplete_visible = False

def main():
    root = tk.Tk()
    style = ttk.Style(root)
    style.theme_use('classic')
    style.configure('Treeview.Heading', background='#555555', foreground='white')
    app = TradingDataParserGUI(root)
    def on_closing():
        try:
            if hasattr(app, 'progress_timer_id') and app.progress_timer_id:
                root.after_cancel(app.progress_timer_id)
            app.save_config() # Save config on app close
            root.quit()
            root.destroy()
        except Exception as e:
            print(f"Error during cleanup: {e}")
            sys.exit(0)
    root.protocol("WM_DELETE_WINDOW", on_closing)
    root.mainloop()

if __name__ == "__main__":
    main()
