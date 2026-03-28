#!/usr/bin/env python3
"""
Cycle Trading Data Parser GUI V0.91 for MT4 EA HTML Reports
Automatically detects and parses both History Reports and Backtest Reports.
Features unified parsing logic with automatic report type detection.
Supports both live trading history and MT4 strategy tester reports.
"""
# pyinstaller --onefile --add-data "cycle_parser.ico;." --icon=cycle_parser.ico -w --name=cycle_parser_v2.exe cycle_parser_gui_rovo_v2.py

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
from cycle_parser_v09 import CycleAwareTradingDataParser


# Application Version
APP_VERSION = "V0.91"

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
        self.root.title(f"Cycle Trade Data Parser {APP_VERSION} (Unified History & Backtest)")
        self.root.geometry("960x960")
        self.root.minsize(600, 800)
        icon_path = resource_path('cycle_parser.ico')
        if os.path.exists(icon_path):
            root.iconbitmap(icon_path)
        
        self.progress_queue = queue.Queue()
        self.parser = None
        self.current_file = None
        self.processing = False
        
        self.config_file_path = self._get_config_file_path() # Added for config file
        
        self.setup_treeview_theme()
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

    def setup_treeview_theme(self):
        """Setup custom theme for treeview headers - consolidated styling"""
        style = ttk.Style()
        
        # Use classic theme as base
        style.theme_use('classic')
        
        # Configure treeview heading appearance
        style.configure('Treeview.Heading', 
                       background='#555555',           # Dark gray background
                       foreground='white',             # White text
                       font=('TkDefaultFont', 9, 'bold'),  # Bold font
                       relief='raised',                # Raised appearance
                       borderwidth=1,                  # Border thickness
                       padding=(5, 5))                 # Padding (horizontal, vertical) - makes headers thicker
        
        # Configure hover states
        style.map('Treeview.Heading',
                  background=[('active', '#404040'),    # Darker gray on hover
                             ('!active', '#555555')])   # Normal dark gray
        
        # Ensure text color works with both states
        style.map('Treeview.Heading',
                  foreground=[('active', 'white'),      # White text on hover
                             ('!active', 'white')])     # White text normal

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
        columns = ("ID", "Trade Group", "Type", "Start", "End", "Duration", "Trades", "Profit")
        self.buy_tree = ttk.Treeview(buy_frame, columns=columns, show="headings", height=15)
        
        # Define column widths and setup
        column_widths = {"ID": 40, "Trade Group": 140, "Type": 40, "Start": 150, "End": 150, "Duration": 80, "Trades": 40, "Profit": 110}
        for col in columns:
            self.buy_tree.heading(col, text=col, command=lambda c=col: self.sort_treeview(self.buy_tree, c, False))
            self.buy_tree.column(col, width=column_widths[col], anchor='center')  # Center alignment
        
        # Store original data for sorting
        self.buy_tree_original_data = []
        self.buy_tree_sort_states = {}  # Track sort state for each column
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
        columns = ("ID", "Trade Group", "Type", "Start", "End", "Duration", "Trades", "Profit")
        self.sell_tree = ttk.Treeview(sell_frame, columns=columns, show="headings", height=15)
        
        # Define column widths and setup
        column_widths = {"ID": 40, "Trade Group": 140, "Type": 40, "Start": 150, "End": 150, "Duration": 80, "Trades": 40, "Profit": 110}
        for col in columns:
            self.sell_tree.heading(col, text=col, command=lambda c=col: self.sort_treeview(self.sell_tree, c, False))
            self.sell_tree.column(col, width=column_widths[col], anchor='center')  # Center alignment
        
        # Store original data for sorting
        self.sell_tree_original_data = []
        self.sell_tree_sort_states = {}  # Track sort state for each column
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
        columns = ("Order ID", "Symbol", "Magic #", "Direction", "Open Time", "Close Time", "Duration", "Profit")
        self.trades_tree = ttk.Treeview(trades_frame, columns=columns, show="headings", height=15)
        
        # Define column widths and setup
        column_widths = {"Order ID": 80, "Symbol": 50, "Magic #": 70, "Direction": 50, "Open Time": 150, "Close Time": 150, "Duration": 60, "Profit": 110}
        for col in columns:
            self.trades_tree.heading(col, text=col, command=lambda c=col: self.sort_treeview(self.trades_tree, c, False))
            self.trades_tree.column(col, width=column_widths[col], anchor='center')  # Center alignment
        
        # Store original data for sorting
        self.trades_tree_original_data = []
        self.trades_tree_sort_states = {}  # Track sort state for each column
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
            
            self.progress_queue.put(("progress", 20, "Parsing HTML file (auto-detecting type)..."))
            # Parse with automatic report type detection
            self.parser.parse_html_streaming()
            
            self.progress_queue.put(("progress", 40, f"Processing {self.parser.report_type} report..."))
            # Process trades based on detected report type
            self.parser.process_trades()
            
            self.progress_queue.put(("progress", 60, "Identifying trade cycles..."))
            self.parser.identify_trade_cycles_by_group()
            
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
        self.set_status(f"COMPLETE: Processed {len(self.parser.closed_trades)} trades from {self.parser.report_type.upper()} report - Found {len(self.parser.buy_cycles)} buy and {len(self.parser.sell_cycles)} sell cycles. Skipped {len(self.parser.skipped_rows)} rows.")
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
            # Apply streak coloring to the summary
            self.apply_streak_coloring(self.summary_text, summary_content)
        except Exception as e:
            error_msg = f"Error generating summary: {str(e)}"
            self.summary_text.config(state="normal")
            self.summary_text.delete(1.0, tk.END)
            self.summary_text.insert(1.0, error_msg)
            self.summary_text.config(state="disabled")
    
    def populate_buy_cycles(self):
        self.buy_tree_original_data = []
        self.buy_tree_sort_states = {}  # Reset sort states
        for cycle in self.parser.buy_cycles:
            trade_group = cycle.get('trade_group', cycle.get('direction', 'UNKNOWN'))
            values = (cycle['cycle_id'], trade_group, cycle['type'], cycle['cycle_start_time'].strftime('%Y.%m.%d %H:%M'), cycle['cycle_end_time'].strftime('%Y.%m.%d %H:%M'), f"{cycle['duration_hours']:.1f}h", cycle['total_trades'], f"${cycle['total_profit']:.2f}")
            self.buy_tree_original_data.append(values)
            self.buy_tree.insert("", "end", values=values)
    
    def populate_sell_cycles(self):
        self.sell_tree_original_data = []
        self.sell_tree_sort_states = {}  # Reset sort states
        for cycle in self.parser.sell_cycles:
            trade_group = cycle.get('trade_group', cycle.get('direction', 'UNKNOWN'))
            values = (cycle['cycle_id'], trade_group, cycle['type'], cycle['cycle_start_time'].strftime('%Y.%m.%d %H:%M'), cycle['cycle_end_time'].strftime('%Y.%m.%d %H:%M'), f"{cycle['duration_hours']:.1f}h", cycle['total_trades'], f"${cycle['total_profit']:.2f}")
            self.sell_tree_original_data.append(values)
            self.sell_tree.insert("", "end", values=values)
    
    def populate_all_trades(self):
        self.trades_tree_original_data = []
        self.trades_tree_sort_states = {}  # Reset sort states
        for trade in self.parser.closed_trades:
            symbol = trade.get('symbol', 'N/A') if trade.get('symbol') else 'N/A'
            magic_num = trade.get('magic_number', 'N/A') if trade.get('magic_number') else 'N/A'
            values = (trade['order_id'], symbol, magic_num, trade['trade_direction'].upper(), trade['open_time'].strftime('%Y.%m.%d %H:%M'), trade['close_time'].strftime('%Y.%m.%d %H:%M'), f"{trade['duration_hours']:.1f}h", f"${trade['profit']:.2f}" if trade['profit'] else "N/A")
            self.trades_tree_original_data.append(values)
            self.trades_tree.insert("", "end", values=values)
    
    def sort_treeview(self, tree, col, reverse):
        """Sort treeview contents when a column header is clicked"""
        # Determine which sort states and original data to use
        if tree == self.buy_tree:
            sort_states = self.buy_tree_sort_states
            original_data = self.buy_tree_original_data
        elif tree == self.sell_tree:
            sort_states = self.sell_tree_sort_states
            original_data = self.sell_tree_original_data
        elif tree == self.trades_tree:
            sort_states = self.trades_tree_sort_states
            original_data = self.trades_tree_original_data
        else:
            return  # Unknown tree
        
        # Get current sort state for this column (0=original, 1=ascending, 2=descending)
        current_state = sort_states.get(col, 0)
        
        # Get column index
        col_idx = tree['columns'].index(col)
        
        # Clear the treeview
        tree.delete(*tree.get_children())
        
        # RESET ALL OTHER COLUMNS before setting new state
        for column in tree['columns']:
            if column != col:  # Don't reset the clicked column
                sort_states[column] = 0  # Reset to original state
                tree.heading(column, text=column)  # Remove indicators
        
        # Cycle through sort states: original -> ascending -> descending -> original
        if current_state == 0:  # Currently original, sort ascending
            # Get current data and sort ascending
            data = [(values, i) for i, values in enumerate(original_data)]
            data.sort(key=lambda x: self._get_sort_key(x[0][col_idx]))
            for item in data:
                tree.insert('', 'end', values=item[0])
            sort_states[col] = 1
            tree.heading(col, text=f"{col} ^")
            
        elif current_state == 1:  # Currently ascending, sort descending
            # Get current data and sort descending
            data = [(values, i) for i, values in enumerate(original_data)]
            data.sort(key=lambda x: self._get_sort_key(x[0][col_idx]), reverse=True)
            for item in data:
                tree.insert('', 'end', values=item[0])
            sort_states[col] = 2
            tree.heading(col, text=f"{col} v")
            
        else:  # Currently descending, return to original
            # Restore original order
            for values in original_data:
                tree.insert('', 'end', values=values)
            sort_states[col] = 0
            tree.heading(col, text=col)
        
        # Update the header command for next click
        tree.heading(col, command=lambda c=col: self.sort_treeview(tree, c, False))
    
    def _get_sort_key(self, item):
        """Get sort key for different data types"""
        if isinstance(item, (int, float)):
            return (0, item)  # Numbers sort first, by value
        elif isinstance(item, str):
            # Handle dollar amounts
            if item.startswith('$'):
                try:
                    return (0, float(item.replace('$', '').replace(',', '')))
                except ValueError:
                    pass
            
            # Handle hour durations
            if item.endswith('h'):
                try:
                    return (0, float(item[:-1]))
                except ValueError:
                    pass
            
            # Handle dates in format YYYY.MM.DD HH:MM
            if len(item) >= 16 and item[4] == '.' and item[7] == '.' and item[13] == ':':
                try:
                    from datetime import datetime
                    dt = datetime.strptime(item, '%Y.%m.%d %H:%M')
                    return (0, dt.timestamp())
                except ValueError:
                    pass
            
            # Handle N/A values
            if item == 'N/A':
                return (2, '')  # N/A sorts last
                
            # Try to convert to number if possible
            try:
                return (0, int(item))
            except ValueError:
                try:
                    return (0, float(item))
                except ValueError:
                    return (1, item.lower())  # Sort strings case-insensitive
        
        return (3, str(item))  # Fallback for other types
    
    def apply_streak_coloring(self, text_widget, content):
        """
        Single function to apply streak coloring to any text widget.
        Colors TP streaks based on consecutive count:
        - Every 5 streaks changes color family
        - Within family: very dark to medium dark to slight dark to normal to bright
        """
        # Color families (each has 5 shades: very dark to bright)
        color_families = [
            # Purple family (streaks 1-5)
            ["#4A0E4E", "#6A1B6E", "#8B2A8B", "#9932CC", "#BA55D3"],
            # Red family (streaks 6-10)  
            ["#4A0000", "#6A0000", "#8B0000", "#B22222", "#DC143C"],
            # Blue family (streaks 11-15)
            ["#000080", "#0000CD", "#0000FF", "#4169E1", "#6495ED"],
            # Green family (streaks 16-20)
            ["#006400", "#228B22", "#32CD32", "#7CFC00", "#ADFF2F"],
            # Orange family (streaks 21-25)
            ["#8B4513", "#CD853F", "#DAA520", "#FF8C00", "#FFA500"],
            # Teal family (streaks 26-30)
            ["#2F4F4F", "#008080", "#20B2AA", "#48D1CC", "#7FFFD4"]
        ]
        
        # Configure color tags
        for family_idx, family in enumerate(color_families):
            for shade_idx, color in enumerate(family):
                tag_name = f"streak_{family_idx}_{shade_idx}"
                text_widget.tag_configure(tag_name, foreground=color, font=("TkDefaultFont", 9, "bold"))
        
        # Configure default tags
        text_widget.tag_configure("sl_text", foreground="red", font=("TkDefaultFont", 9, "bold"))
        text_widget.tag_configure("normal_text", foreground="black")
        
        # Clear existing content
        text_widget.config(state="normal")
        text_widget.delete(1.0, tk.END)
        
        # Process content line by line
        lines = content.split('\n')
        for line in lines:
            # Look for streak patterns like [TP,TP,SL,TP,TP]
            if '[' in line and ']' in line:
                # Split line into parts: before bracket, bracket content, after bracket
                before_bracket = line[:line.find('[')]
                bracket_start = line.find('[')
                bracket_end = line.find(']') + 1
                bracket_content = line[bracket_start:bracket_end]
                after_bracket = line[bracket_end:]
                
                # Insert before bracket normally
                text_widget.insert(tk.END, before_bracket, "normal_text")
                
                # Process bracket content
                if bracket_content.startswith('[') and bracket_content.endswith(']'):
                    # Extract streak items
                    streak_items = bracket_content[1:-1].split(',')
                    
                    text_widget.insert(tk.END, '[', "normal_text")
                    
                    tp_streak_count = 0
                    for i, item in enumerate(streak_items):
                        item = item.strip()
                        
                        if item == 'TP':
                            tp_streak_count += 1
                            # Calculate color based on streak position
                            family_idx = (tp_streak_count - 1) // 5
                            shade_idx = (tp_streak_count - 1) % 5
                            
                            # Ensure we don't exceed available color families
                            if family_idx >= len(color_families):
                                family_idx = len(color_families) - 1
                                shade_idx = 4  # Use brightest color of last family
                            
                            tag_name = f"streak_{family_idx}_{shade_idx}"
                            text_widget.insert(tk.END, item, tag_name)
                        else:
                            # Reset TP streak count on non-TP
                            tp_streak_count = 0
                            if item == 'SL':
                                text_widget.insert(tk.END, item, "sl_text")
                            else:
                                text_widget.insert(tk.END, item, "normal_text")
                        
                        # Add comma separator if not last item
                        if i < len(streak_items) - 1:
                            text_widget.insert(tk.END, ',', "normal_text")
                    
                    text_widget.insert(tk.END, ']', "normal_text")
                else:
                    # If bracket content is malformed, insert normally
                    text_widget.insert(tk.END, bracket_content, "normal_text")
                
                # Insert after bracket normally
                text_widget.insert(tk.END, after_bracket, "normal_text")
            else:
                # No brackets, insert line normally
                text_widget.insert(tk.END, line, "normal_text")
            
            # Add newline if not last line
            if line != lines[-1]:
                text_widget.insert(tk.END, '\n', "normal_text")
        
        text_widget.config(state="disabled")
    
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
    # All styling is now handled in TradingDataParserGUI.setup_treeview_theme()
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
