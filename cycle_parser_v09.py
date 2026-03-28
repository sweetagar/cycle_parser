#!/usr/bin/env python3
"""
Cycle Trading Data Parser for MT4 EA HTML Reports V0.9
Automatically detects and parses both History Reports and Backtest Reports.
Features unified parsing logic with automatic report type detection.
Supports both live trading history and MT4 strategy tester reports.
"""

# pyinstaller --onefile --name=cycle_trade_parser_rovo_v2.exe cycle_parser_rovo_v2.py

import re
import pandas as pd
from lxml import etree
from datetime import datetime, timedelta
from collections import defaultdict
import json
import numpy as np

source_file = "data/test_report.htm"

class CycleAwareTradingDataParser:
    def __init__(self, html_file_path, app_version="V0.9"):
        self.parser_title = (f"TRADING CYCLE ANALYSIS {app_version}\n" 
                             f"CYCLE Parser (History & Backtest Reports)")
        self.html_file_path = html_file_path
        self.app_version = app_version
        self.report_type = None  # Will be set during parsing: 'HISTORY' or 'BACKTEST'
        self.trades = []  # Only used for backtest reports
        self.open_trades = {}  # order_id -> trade_data (only for backtest)
        self.closed_trades = []  # Final result for both report types
        self.buy_cycles = []  # Buy trade cycles
        self.sell_cycles = []  # Sell trade cycles
        self.header_map = {}  # Column name to index mapping
        self.skipped_rows = []  # Track rows that failed parsing
        self.trade_groups = {}  # Store trade groups for summary display
    
    def _create_header_mapping(self, headers):
        """Create a mapping from column names to their indices"""
        header_map = {}
        header_patterns = {
            'trade_num': ['#', 'ticket', 'trade', 'number', 'id'],
            'time': ['time', 'date', 'datetime', 'timestamp'],
            'type': ['type', 'operation', 'action', 'side'],
            'order': ['order', 'ticket', 'position', 'deal'],
            'size': ['size', 'volume', 'lot', 'lots', 'amount'],
            'price': ['price', 'open', 'entry', 'rate'],
            'sl': ['s / l', 'sl', 'stop loss', 'stoploss', 'stop_loss'],
            'tp': ['t / p', 'tp', 'take profit', 'takeprofit', 'take_profit'],
            'profit': ['profit', 'p/l', 'pnl', 'gain', 'loss'],
            'balance': ['balance', 'equity', 'account']
        }
        
        normalized_headers = [h.lower() for h in headers]
        
        for field, patterns in header_patterns.items():
            for i, header in enumerate(normalized_headers):
                for pattern in patterns:
                    if pattern in header:
                        header_map[field] = i
                        break
                if field in header_map:
                    break
        
        return header_map

    def detect_report_type(self, headers):
        """Auto-detect report type based on header structure and content"""
        normalized_headers = [h.lower().strip() for h in headers]
        
        # History Report Detection:
        # - Has "Ticket" column (unique identifier)
        # - Has both "Open Time" and "Close Time" columns
        # - Typically has 14 columns
        has_ticket = any('ticket' in h for h in normalized_headers)
        has_open_time = any('open time' in h for h in normalized_headers)
        has_close_time = any('close time' in h for h in normalized_headers)
        
        if has_ticket and has_open_time and has_close_time and len(headers) >= 14:
            return 'HISTORY'
        
        # Backtest Report Detection:
        # - Has "#" column (sequential trade number)
        # - Has "Order" column (separate from trade number)
        # - Typically has 10 columns
        # - Has "Time" column (single time, not open/close)
        has_hash = any('#' == h.strip() for h in headers)
        has_order = any('order' in h for h in normalized_headers)
        has_single_time = any(h == 'time' for h in normalized_headers)
        
        if has_hash and has_order and has_single_time and len(headers) >= 8 and len(headers) <= 12:
            return 'BACKTEST'
        
        # If we can't determine, raise an error with diagnostic info
        raise ValueError(f"Unable to determine report type. Headers: {headers}")

    def parse_html_streaming(self):
        """Enhanced parser with automatic report type detection and routing."""
        print("Reading HTML file using streaming parser...")
        
        # Use the 'html=True' argument to handle potentially malformed HTML
        context = etree.iterparse(self.html_file_path, events=('end',), tag='tr', html=True)
        header_found = False

        for event, elem in context:
            # Extract cell texts. Handle both 'th' (for header) and 'td' (for data)
            cells = [c.text.strip() if c.text else '' for c in elem.findall('.//td')]

            if not header_found:
                # The real header has a specific bgcolor and content
                if elem.attrib.get('bgcolor') == '#C0C0C0':
                    potential_headers = [c.text.strip() if c.text else '' for c in elem.findall('.//td')]
                    
                    # Enhanced header validation for both report types
                    headers_lower = [h.lower() for h in potential_headers]
                    
                    # Check for basic trading table patterns
                    has_basic_patterns = any('time' in h for h in headers_lower) and \
                                       any('type' in h for h in headers_lower) and \
                                       (any('profit' in h for h in headers_lower) or any('p/l' in h for h in headers_lower))
                    
                    if has_basic_patterns and len(potential_headers) >= 8:
                        # Detect report type
                        self.report_type = self.detect_report_type(potential_headers)
                        print(f"Detected report type: {self.report_type}")
                        
                        # Create header mapping
                        self.header_map = self._create_header_mapping(potential_headers)
                        print(f"Found trade table with headers: {potential_headers}")
                        print(f"Created header mapping: {self.header_map}")
                        header_found = True
                        
                        # Clean up and continue
                        elem.clear()
                        while elem.getprevious() is not None:
                            del elem.getparent()[0]
                        continue
            
            # If header found, route to appropriate parsing method
            if header_found and len(cells) >= 8:
                if self.report_type == 'HISTORY':
                    # Parse directly to closed_trades for history reports
                    # Extract magic number from title attribute if available
                    magic_number = None
                    first_td = elem.find('.//td')
                    if first_td is not None and 'title' in first_td.attrib:
                        title_attr = first_td.attrib['title']
                        if title_attr and '#' in title_attr:
                            import re
                            magic_match = re.search(r'#(\d+)', title_attr)
                            if magic_match:
                                magic_number = int(magic_match.group(1))
                    
                    closed_trade = self._parse_history_trade_row(cells, magic_number)
                    if closed_trade:
                        self.closed_trades.append(closed_trade)
                    else:
                        self.skipped_rows.append(cells)
                else:
                    # Parse to trades for backtest reports (existing logic)
                    trade_data = self._parse_backtest_trade_row(cells)
                    if trade_data:
                        self.trades.append(trade_data)
                    else:
                        self.skipped_rows.append(cells)
            
            # Clean up the element to save memory
            elem.clear()
            while elem.getprevious() is not None:
                del elem.getparent()[0]

        if not header_found:
            raise ValueError("Could not find a valid trade data table header in the HTML file.")

        # Sort and report results based on report type
        if self.report_type == 'HISTORY':
            self.closed_trades.sort(key=lambda x: x['order_id'])
            print(f"Parsed {len(self.closed_trades)} closed trades from history report")
            return self.closed_trades
        else:
            self.trades.sort(key=lambda x: x['trade_num'])
            print(f"Parsed {len(self.trades)} trade records from backtest report")
            return self.trades

    def _get_cell_value(self, cells, field_name, default=None, value_type=str):
        """Get cell value using header mapping with fallback to positional"""
        try:
            if field_name in self.header_map:
                index = self.header_map[field_name]
                if index < len(cells):
                    text = cells[index]
                    if text and text != '':
                        if value_type == int:
                            return int(text)
                        elif value_type == float:
                            return float(text)
                        else:
                            return text
            return default
        except (ValueError, IndexError):
            return default

    def _parse_backtest_trade_row(self, cells):
        """Parse a single trade row from backtest report using dynamic header mapping"""
        try:
            trade_num = self._get_cell_value(cells, 'trade_num', value_type=int)
            time_str = self._get_cell_value(cells, 'time')
            trade_type = self._get_cell_value(cells, 'type')
            order_id = self._get_cell_value(cells, 'order', value_type=int)
            size = self._get_cell_value(cells, 'size', value_type=float)
            price = self._get_cell_value(cells, 'price', value_type=float)
            sl = self._get_cell_value(cells, 'sl', value_type=float)
            tp = self._get_cell_value(cells, 'tp', value_type=float)
            profit = self._get_cell_value(cells, 'profit', value_type=float)
            balance = self._get_cell_value(cells, 'balance', value_type=float)

            if trade_num is None or time_str is None or trade_type is None or order_id is None:
                return None
            
            trade_time = datetime.strptime(time_str, '%Y.%m.%d %H:%M')
            
            return {
                'trade_num': trade_num, 'time': trade_time, 'type': trade_type,
                'order_id': order_id, 'size': size, 'price': price, 'sl': sl,
                'tp': tp, 'profit': profit, 'balance': balance
            }
        except (ValueError, IndexError) as e:
            # print(f"Skipping row due to parsing error: {e} | Row data: {cells}")
            return None
            
    def _parse_history_trade_row(self, cells, magic_number=None):
        """Parse a single trade row from history report directly to closed_trades format"""
        try:
            # Get basic data directly from cells
            if len(cells) < 14:  # History report should have at least 14 columns
                return None
                
            # Direct access to cells by position
            # ['Ticket', 'Open Time', 'Type', 'Size', 'Item', 'Price', 'S / L', 'T / P', 'Close Time', 'Price', 'Commission', 'Taxes', 'Swap', 'Profit']
            ticket = int(cells[0]) if cells[0] and cells[0].isdigit() else None
            open_time_str = cells[1]
            trade_type = cells[2].lower()
            size = float(cells[3]) if cells[3] and cells[3] != '' else None
            symbol = cells[4]  # Extract symbol from Item column
            open_price = float(cells[5]) if cells[5] and cells[5] != '' else None
            
            # Close time and price are at specific positions
            close_time_str = cells[8]
            close_price = float(cells[9]) if cells[9] and cells[9] != '' else None
            
            # Profit is the last column
            profit = float(cells[13]) if cells[13] and cells[13] != '' else None
            
            # Profit is already extracted above, remove duplicate
            
            # Skip non-trade rows (like balance entries)
            if trade_type not in ['buy', 'sell']:
                return None
                
            # Skip rows with missing critical data
            if not ticket or not open_time_str or not close_time_str or profit is None:
                return None
            
            # Parse dates
            open_time = datetime.strptime(open_time_str, '%Y.%m.%d %H:%M:%S')
            close_time = datetime.strptime(close_time_str, '%Y.%m.%d %H:%M:%S')
            
            # Calculate duration
            duration = close_time - open_time
            duration_hours = duration.total_seconds() / 3600
            
            # Create closed trade record directly with symbol and magic_number as 2nd and 3rd columns
            closed_trade = {
                'order_id': ticket,  # Use ticket as order_id
                'symbol': symbol,  # Symbol from Item column (2nd column)
                'magic_number': magic_number,  # Magic number from title attribute (3rd column)
                'trade_direction': trade_type,
                'open_time': open_time,
                'close_time': close_time,
                'size': size,
                'open_price': open_price,
                'close_price': close_price,
                'profit': profit,
                'duration': duration,
                'duration_hours': duration_hours,
                'open_trade_num': ticket,  # Same as order_id for history
                'close_trade_num': ticket  # Same as order_id for history
            }
            
            return closed_trade
            
        except (ValueError, IndexError, AttributeError) as e:
            # Silently skip problematic rows
            # print(f"Skipping history row due to parsing error: {e} | Row data: {cells}")
            return None
    
    def process_trades(self):
        """Unified entry point for processing trades based on report type"""
        if self.report_type == 'HISTORY':
            # For history reports, trades are already in closed_trades
            print(f"History report: {len(self.closed_trades)} closed trades ready for cycle analysis")
            return self.closed_trades
        else:
            # For backtest reports, use the existing match_trades logic
            return self.match_trades()
    
    def match_trades(self):
        """Match open and close trades by order ID (only for backtest reports)"""
        if self.report_type == 'HISTORY':
            print("History report: Skipping trade matching (already processed)")
            return self.closed_trades
            
        print("Backtest report: Matching open and close trades...")
        
        orphaned_closes = []
        
        for trade in self.trades:
            if trade['type'] in ['buy', 'sell']:
                self.open_trades[trade['order_id']] = trade
            
            elif trade['type'] == 'close':
                order_id = trade['order_id']
                if order_id in self.open_trades:
                    open_trade = self.open_trades[order_id]
                    
                    matched_trade = {
                        'order_id': order_id,
                        'symbol': None,  # Not available in backtest reports (2nd column)
                        'magic_number': None,  # Not available in backtest reports (3rd column)
                        'trade_direction': open_trade['type'],
                        'open_time': open_trade['time'],
                        'close_time': trade['time'],
                        'size': open_trade['size'],
                        'open_price': open_trade['price'],
                        'close_price': trade['price'],
                        'profit': trade['profit'],
                        'duration': trade['time'] - open_trade['time'],
                        'duration_hours': (trade['time'] - open_trade['time']).total_seconds() / 3600,
                        'open_trade_num': open_trade['trade_num'],
                        'close_trade_num': trade['trade_num']
                    }
                    
                    self.closed_trades.append(matched_trade)
                    del self.open_trades[order_id]
                else:
                    orphaned_closes.append(order_id)
        
        print(f"Matched {len(self.closed_trades)} complete trades")
        print(f"Remaining open trades: {len(self.open_trades)}")
        if orphaned_closes:
            print(f"Note: {len(orphaned_closes)} close trades found without matching open trades (likely opened before report period)")
            
        return self.closed_trades
    
    def identify_trade_cycles_by_group(self):
        """Identify trade cycles with unified grouping by symbol, magic number, and direction"""
        print("Identifying trade cycles by group...")
        
        # Group trades by (symbol, magic_num, direction)
        # For backtest: symbol=None, magic_num=None -> all group together
        # For history: symbol='hk50', magic_num=250600 -> separate groups
        trade_groups = {}
        
        for trade in self.closed_trades:
            # Get grouping key - None values will group together for backtest
            symbol = trade.get('symbol')
            magic_num = trade.get('magic_number') 
            direction = trade['trade_direction']
            
            group_key = (symbol, magic_num, direction)
            
            if group_key not in trade_groups:
                trade_groups[group_key] = []
            trade_groups[group_key].append(trade)
        
        # Debug output
        if self.report_type == 'HISTORY':
            print(f"Found {len(trade_groups)} unique (symbol, magic_num, direction) groups:")
            for (symbol, magic_num, direction), trades in trade_groups.items():
                print(f"  {symbol} | Magic:{magic_num} | {direction.upper()}: {len(trades)} trades")
        else:
            buy_count = sum(len(trades) for (s, m, d), trades in trade_groups.items() if d == 'buy')
            sell_count = sum(len(trades) for (s, m, d), trades in trade_groups.items() if d == 'sell')
            print(f"Buy trades: {buy_count}, Sell trades: {sell_count}")
        
        # Store trade groups for summary display
        self.trade_groups = trade_groups
        
        # Process each group using unified cycle logic
        self.buy_cycles = []
        self.sell_cycles = []
        
        # Global cycle ID counter - increments for each new cycle across all groups
        global_cycle_id = 1
        
        for (symbol, magic_num, direction), trades in trade_groups.items():
            # Create descriptive trade group label
            if self.report_type == 'HISTORY':
                trade_group = f'{direction.upper()}-{symbol}-{magic_num}'
            else:
                trade_group = direction.upper()
                
            # Identify cycles for this group with global cycle IDs
            cycles, global_cycle_id = self._identify_cycles_for_group(trades, trade_group, global_cycle_id)
            
            if direction == 'buy':
                self.buy_cycles.extend(cycles)
            else:
                self.sell_cycles.extend(cycles)
        
        print(f"Total cycles: {len(self.buy_cycles)} buy, {len(self.sell_cycles)} sell")
        self._verify_all_trades_accounted()
    
    def _identify_cycles_for_group(self, trades, trade_group, start_cycle_id=1):
        """
        Identify cycles for a trade group using a performant linear scan approach.
        Returns cycles and the next available cycle ID.
        
        Args:
            trades: List of trades to process
            trade_group: Trade group label for the cycles
            start_cycle_id: Starting cycle ID (default: 1)
        """
        if not trades:
            return [], start_cycle_id

        sorted_trades = sorted(trades, key=lambda x: x['open_time'])
        
        active_cycles = []
        completed_cycles = []
        cycle_id_counter = start_cycle_id

        for trade in sorted_trades:
            assigned_to_cycle = False
            
            for cycle in active_cycles:
                if trade['open_time'] <= cycle['latest_close_time']:
                    cycle['trades'].append(trade)
                    if trade['close_time'] > cycle['latest_close_time']:
                        cycle['latest_close_time'] = trade['close_time']
                    assigned_to_cycle = True
                    break

            if not assigned_to_cycle:
                new_cycle = {
                    'cycle_id': cycle_id_counter,
                    'trade_group': trade_group,  # Use trade_group as primary field
                    'direction': trade_group,    # Keep direction for backward compatibility
                    'trades': [trade],
                    'latest_close_time': trade['close_time']
                }
                active_cycles.append(new_cycle)
                cycle_id_counter += 1

            remaining_active_cycles = []
            for cycle in active_cycles:
                if cycle['latest_close_time'] < trade['open_time']:
                    completed_cycles.append(cycle)
                else:
                    remaining_active_cycles.append(cycle)
            active_cycles = remaining_active_cycles

        completed_cycles.extend(active_cycles)

        finalized_cycles = []
        for cycle in completed_cycles:
            total_profit = sum(t['profit'] for t in cycle['trades'] if t['profit'] is not None)
            closure_type = 'TP' if total_profit > 0 else 'SL' if total_profit < 0 else 'BREAKEVEN'
            cycle_start_time = min(t['open_time'] for t in cycle['trades'])
            cycle_end_time = max(t['close_time'] for t in cycle['trades'])

            finalized_cycle = {
                'cycle_id': cycle['cycle_id'],
                'trade_group': cycle['trade_group'],  # Primary field
                'direction': cycle['direction'],      # Keep for backward compatibility
                'type': closure_type,
                'cycle_start_time': cycle_start_time,
                'cycle_end_time': cycle_end_time,
                'total_trades': len(cycle['trades']),
                'total_profit': total_profit,
                'avg_profit_per_trade': total_profit / len(cycle['trades']) if cycle['trades'] else 0,
                'duration': cycle_end_time - cycle_start_time,
                'duration_hours': (cycle_end_time - cycle_start_time).total_seconds() / 3600,
                'order_ids': [t['order_id'] for t in cycle['trades']],
                'trades': cycle['trades']
            }
            finalized_cycles.append(finalized_cycle)

        return sorted(finalized_cycles, key=lambda x: x['cycle_start_time']), cycle_id_counter
    
    def _verify_all_trades_accounted(self):
        """Verify that all trades are accounted for in cycles"""
        all_cycle_order_ids = set()
        for cycle in self.buy_cycles:
            all_cycle_order_ids.update(cycle['order_ids'])
        for cycle in self.sell_cycles:
            all_cycle_order_ids.update(cycle['order_ids'])
        
        all_closed_order_ids = set(t['order_id'] for t in self.closed_trades)
        missing_trades = all_closed_order_ids - all_cycle_order_ids
        
        print(f"\nVerification Results:")
        print(f"Total closed trades: {len(all_closed_order_ids)}")
        print(f"Trades in cycles: {len(all_cycle_order_ids)}")
        print(f"Missing trades: {len(missing_trades)}")
        
        if missing_trades:
            print(f"Missing order IDs: {sorted(list(missing_trades))[:10]}...")
        else:
            print("✅ ALL TRADES ACCOUNTED FOR!")
    
    def _prepare_cycle_for_export(self, cycle):
        """Prepare a single cycle for export by converting complex fields to strings"""
        # Create export dict with explicit order to preserve column sequence
        cycle_export = {
            'cycle_id': cycle['cycle_id'],
            'trade_group': cycle['trade_group'],
            'type': cycle['type'],
            'cycle_start_time': cycle['cycle_start_time'],
            'cycle_end_time': cycle['cycle_end_time'],
            'total_trades': cycle['total_trades'],
            'total_profit': cycle['total_profit'],
            'avg_profit_per_trade': cycle['avg_profit_per_trade'],
            'duration': cycle['duration'],
            'duration_hours': cycle['duration_hours'],
            'order_ids': str(cycle['order_ids'])  # Convert to string for CSV
        }
        
        return cycle_export
    
    def _extract_cycle_details(self, cycles):
        """Extract detailed trade information from cycles"""
        cycle_details = []
        for cycle in cycles:
            for trade in cycle['trades']:
                detail = {
                    'cycle_id': cycle['cycle_id'],
                    'trade_group': cycle['direction'],  # Renamed from 'direction' to 'trade_group'
                    'cycle_type': cycle['type'],
                    'cycle_start_time': cycle['cycle_start_time'],
                    'cycle_end_time': cycle['cycle_end_time'],
                    'cycle_total_profit': cycle['total_profit'],
                    'order_id': trade['order_id'],
                    'trade_profit': trade['profit'],
                    'open_time': trade['open_time'],
                    'close_time': trade['close_time']
                }
                cycle_details.append(detail)
        return cycle_details

    def export_cycle_data(self, output_prefix=None):
        """Export cycle-aware data to CSV files in data folder with a timestamp."""
        print("Exporting cycle-aware data to CSV files...")

        if output_prefix is None:
            import os
            os.makedirs('data', exist_ok=True)
            html_basename = os.path.splitext(os.path.basename(self.html_file_path))[0]
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            output_prefix = os.path.join('data', f"{html_basename}_{timestamp}")
        
        if self.closed_trades:
            df_trades = pd.DataFrame(self.closed_trades)
            df_trades.to_csv(f'{output_prefix}_all_trades.csv', index=False)
            print(f"Exported {len(self.closed_trades)} trades to {output_prefix}_all_trades.csv")
        
        all_cycles = [self._prepare_cycle_for_export(c) for c in self.buy_cycles + self.sell_cycles]
        if all_cycles:
            df_cycles = pd.DataFrame(all_cycles)
            df_cycles.to_csv(f'{output_prefix}_trade_cycles.csv', index=False)
            print(f"Exported {len(all_cycles)} trade cycles to {output_prefix}_trade_cycles.csv")
        
        cycle_details = self._extract_cycle_details(self.buy_cycles + self.sell_cycles)
        if cycle_details:
            df_cycle_details = pd.DataFrame(cycle_details)
            df_cycle_details.to_csv(f'{output_prefix}_cycle_details.csv', index=False)
            print(f"Exported {len(cycle_details)} cycle trade details to {output_prefix}_cycle_details.csv")
    
    def _analyze_cycles_by_direction(self, cycles, direction_name):
        """Analyze cycles for a specific direction (buy or sell)"""
        if not cycles:
            return {}
        
        sl_cycles = [c for c in cycles if c['type'] == 'SL']
        tp_cycles = [c for c in cycles if c['type'] == 'TP']
        
        analysis = {
            'total_cycles': len(cycles),
            'sl_cycles': len(sl_cycles),
            'tp_cycles': len(tp_cycles),
            'total_profit': sum(c['total_profit'] for c in cycles),
            'avg_trades_per_cycle': np.mean([c['total_trades'] for c in cycles]),
            'avg_duration_hours': np.mean([c['duration_hours'] for c in cycles])
        }
        
        if sl_cycles:
            sl_profits = [c['total_profit'] for c in sl_cycles]
            analysis[f'{direction_name.lower()}_sl_analysis'] = {
                'total_sl_cycles': len(sl_cycles),
                'total_sl_loss': sum(sl_profits),
                'avg_sl_loss': np.mean(sl_profits),
                'max_sl_loss': min(sl_profits), # Loss is negative, so min is max loss
                'min_sl_loss': max(sl_profits)  # Max is min loss (closer to zero)
            }
        
        if tp_cycles:
            tp_profits = [c['total_profit'] for c in tp_cycles]
            analysis[f'{direction_name.lower()}_tp_analysis'] = {
                'total_tp_cycles': len(tp_cycles),
                'total_tp_profit': sum(tp_profits),
                'avg_tp_profit': np.mean(tp_profits),
                'max_tp_profit': max(tp_profits),
                'min_tp_profit': min(tp_profits)
            }
        
        streak_analysis = self._analyze_consecutive_streaks(cycles)
        analysis['streak_analysis'] = streak_analysis
        
        return analysis
    
    def _analyze_consecutive_streaks(self, cycles):
        """Analyze consecutive TP and SL streaks"""
        if not cycles:
            return {
                'tp_streaks': [], 'sl_streaks': [], 'tp_max': 0, 'tp_min': 0, 'tp_avg': 0, 
                'sl_max': 0, 'sl_min': 0, 'sl_avg': 0
            }
        
        sorted_cycles = sorted(cycles, key=lambda x: x['cycle_start_time'])
        cycle_types = [c['type'] for c in sorted_cycles]
        
        if not cycle_types:
            return {
                'tp_streaks': [], 'sl_streaks': [], 'tp_max': 0, 'tp_min': 0, 'tp_avg': 0, 
                'sl_max': 0, 'sl_min': 0, 'sl_avg': 0
            }
        
        tp_streaks, sl_streaks = [], []
        current_streak = 1
        current_type = cycle_types[0]
        
        for i in range(1, len(cycle_types)):
            if cycle_types[i] == current_type:
                current_streak += 1
            else:
                if current_type == 'TP':
                    tp_streaks.append(current_streak)
                elif current_type == 'SL':
                    sl_streaks.append(current_streak)
                current_type = cycle_types[i]
                current_streak = 1
        
        if current_type == 'TP':
            tp_streaks.append(current_streak)
        elif current_type == 'SL':
            sl_streaks.append(current_streak)
        
        return {
            'tp_streaks': tp_streaks, 'sl_streaks': sl_streaks,
            'tp_max': max(tp_streaks) if tp_streaks else 0,
            'tp_min': min(tp_streaks) if tp_streaks else 0,
            'tp_avg': np.mean(tp_streaks) if tp_streaks else 0,
            'sl_max': max(sl_streaks) if sl_streaks else 0,
            'sl_min': min(sl_streaks) if sl_streaks else 0,
            'sl_avg': np.mean(sl_streaks) if sl_streaks else 0
        }

    def generate_cycle_statistics(self):
        """Generate comprehensive statistics separated by direction"""
        stats = {}
        
        total_trades = len(self.closed_trades)
        buy_trades = [t for t in self.closed_trades if t['trade_direction'] == 'buy']
        sell_trades = [t for t in self.closed_trades if t['trade_direction'] == 'sell']
        
        stats['basic_stats'] = {
            'total_trades': total_trades, 'buy_trades': len(buy_trades),
            'sell_trades': len(sell_trades), 'buy_cycles': len(self.buy_cycles),
            'sell_cycles': len(self.sell_cycles)
        }
        
        if self.buy_cycles:
            stats['buy_cycle_analysis'] = self._analyze_cycles_by_direction(self.buy_cycles, 'buy')
        
        if self.sell_cycles:
            stats['sell_cycle_analysis'] = self._analyze_cycles_by_direction(self.sell_cycles, 'sell')
        
        return stats
    
    def print_summary(self):
        """Generate comprehensive cycle-aware analysis summary as a string."""
        stats = self.generate_cycle_statistics()
        
        output_lines = []
        output_lines.append("="*60)
        output_lines.append(f"{self.parser_title}")
        output_lines.append(f"Report Type: {self.report_type}")
        output_lines.append("="*60)
        
        basic = stats['basic_stats']
        output_lines.append(f"Total Trades: {basic['total_trades']}\n")
        
        # Add trade groups information for history reports
        if self.report_type == 'HISTORY' and self.trade_groups:
            output_lines.append(f"Found {len(self.trade_groups)} unique (symbol, magic_num, direction) groups:")
            
            # Sort groups for consistent display
            sorted_groups = sorted(self.trade_groups.items(), 
                                  key=lambda x: (x[0][0] or '', x[0][1] or 0, x[0][2] or ''))
            
            # Display up to 15 groups
            display_count = min(15, len(sorted_groups))
            for i, ((symbol, magic_num, direction), trades) in enumerate(sorted_groups):
                if i < display_count:
                    # Count cycles for this group
                    cycle_count = sum(1 for c in (self.buy_cycles if direction == 'buy' else self.sell_cycles) 
                                     if c['direction'].startswith(f"{direction.upper()}-{symbol}-{magic_num}"))
                    output_lines.append(f"  {symbol} | Magic:{magic_num} | {direction.upper()}: {len(trades)} trades ({cycle_count} cycles)")
            
            # If more than 15 groups, add ellipsis
            if len(sorted_groups) > display_count:
                output_lines.append("  ...")
            
            # Add total cycles line
            output_lines.append(f"Total cycles: {len(self.buy_cycles)} buy, {len(self.sell_cycles)} sell\n")
        output_lines.append(f"Buy: {basic['buy_trades']} ({basic['buy_cycles']} cycles)")
        if 'buy_cycle_analysis' in stats:
            buy = stats['buy_cycle_analysis']
            output_lines.append(f"  TP: {buy['tp_cycles']} cycles, SL: {buy['sl_cycles']} cycles")
            if 'streak_analysis' in buy:
                streaks = buy['streak_analysis']
                if streaks['tp_max'] > 0:
                    output_lines.append(f"  TP Streaks: max={streaks['tp_max']}, min={streaks['tp_min']}, avg={streaks['tp_avg']:.1f}")
                if 'buy_tp_analysis' in buy:
                    tp_analysis = buy['buy_tp_analysis']
                    output_lines.append(f"  TP Profit: max=${tp_analysis['max_tp_profit']:.2f}, min=${tp_analysis['min_tp_profit']:.2f}, avg=${tp_analysis['avg_tp_profit']:.2f}")
                if streaks['sl_max'] > 0:
                    output_lines.append(f"  SL Streaks: max={streaks['sl_max']}, min={streaks['sl_min']}, avg={streaks['sl_avg']:.1f}")
                if 'buy_sl_analysis' in buy:
                    sl_analysis = buy['buy_sl_analysis']
                    output_lines.append(f"  SL Loss: max=${sl_analysis['max_sl_loss']:.2f}, min=${sl_analysis['min_sl_loss']:.2f}, avg=${sl_analysis['avg_sl_loss']:.2f}")
            output_lines.append(f"  Avg Duration: {buy['avg_duration_hours']:.1f}h\n")
        
        output_lines.append(f"Sell: {basic['sell_trades']} ({basic['sell_cycles']} cycles)")
        if 'sell_cycle_analysis' in stats:
            sell = stats['sell_cycle_analysis']
            output_lines.append(f"  TP: {sell['tp_cycles']} cycles , SL: {sell['sl_cycles']} cycles")
            if 'streak_analysis' in sell:
                streaks = sell['streak_analysis']
                if streaks['tp_max'] > 0:
                    output_lines.append(f"  TP Streaks: max={streaks['tp_max']}, min={streaks['tp_min']}, avg={streaks['tp_avg']:.1f}")
                if 'sell_tp_analysis' in sell:
                    tp_analysis = sell['sell_tp_analysis']
                    output_lines.append(f"  TP Profit: max=${tp_analysis['max_tp_profit']:.2f}, min=${tp_analysis['min_tp_profit']:.2f}, avg=${tp_analysis['avg_tp_profit']:.2f}")
                if streaks['sl_max'] > 0:
                    output_lines.append(f"  SL Streaks: max={streaks['sl_max']}, min={streaks['sl_min']}, avg={streaks['sl_avg']:.1f}")
                if 'sell_sl_analysis' in sell:
                    sl_analysis = sell['sell_sl_analysis']
                    output_lines.append(f"  SL Loss: max=${sl_analysis['max_sl_loss']:.2f}, min=${sl_analysis['min_sl_loss']:.2f}, avg=${sl_analysis['avg_sl_loss']:.2f}")
            output_lines.append(f"  Avg Duration: {sell['avg_duration_hours']:.1f}h\n")
        output_lines.append("="*60)
        if 'buy_cycle_analysis' in stats:
            buy = stats['buy_cycle_analysis']
            buy_cycle_order = [cycle['type'] for cycle in self.buy_cycles]
            buy_order_str = f"[{','.join(buy_cycle_order)}]"
            output_lines.append(f"\nBuy Summary: {buy['total_cycles']} cycles, ${buy['total_profit']:.2f} {buy_order_str}")
        
        if 'sell_cycle_analysis' in stats:
            sell = stats['sell_cycle_analysis']
            sell_cycle_order = [cycle['type'] for cycle in self.sell_cycles]
            sell_order_str = f"[{','.join(sell_cycle_order)}]"
            output_lines.append(f"\nSell Summary: {sell['total_cycles']} cycles, ${sell['total_profit']:.2f} {sell_order_str}")
        
        output_lines.append("\n" + "="*60)
        output_lines.append("CYCLE DETAILS:")
        
        if self.buy_cycles:
            output_lines.append("\nBuy Cycles:")
            # Group cycles by trade_group for better display
            trade_group_cycles = {}
            for cycle in self.buy_cycles:
                trade_group = cycle.get('trade_group', cycle.get('direction', 'UNKNOWN'))
                if trade_group not in trade_group_cycles:
                    trade_group_cycles[trade_group] = []
                trade_group_cycles[trade_group].append(cycle)
            
            # Print cycles grouped by trade_group with trade group labels
            for trade_group, cycles in sorted(trade_group_cycles.items()):
                if self.report_type == 'HISTORY':
                    output_lines.append(f"  {trade_group}:")
                
                for cycle in sorted(cycles, key=lambda x: x['cycle_start_time']):
                    start_time = cycle['cycle_start_time'].strftime('%m-%d %H:%M')
                    end_time = cycle['cycle_end_time'].strftime('%m-%d %H:%M')
                    duration_str = f"{cycle['duration_hours']:.1f}h"
                    
                    if self.report_type == 'HISTORY':
                        output_lines.append(f"    {cycle['cycle_id']}: {start_time} -> {end_time} ({duration_str}) "
                                          f"{cycle['type']} {cycle['total_trades']}T ${cycle['total_profit']:.2f}")
                    else:
                        output_lines.append(f"  {cycle['cycle_id']}: {start_time} -> {end_time} ({duration_str}) "
                                          f"{cycle['type']} {cycle['total_trades']}T ${cycle['total_profit']:.2f}")
        
        if self.sell_cycles:
            output_lines.append("\nSell Cycles:")
            # Group cycles by trade_group for better display
            trade_group_cycles = {}
            for cycle in self.sell_cycles:
                trade_group = cycle.get('trade_group', cycle.get('direction', 'UNKNOWN'))
                if trade_group not in trade_group_cycles:
                    trade_group_cycles[trade_group] = []
                trade_group_cycles[trade_group].append(cycle)
            
            # Print cycles grouped by trade_group with trade group labels
            for trade_group, cycles in sorted(trade_group_cycles.items()):
                if self.report_type == 'HISTORY':
                    output_lines.append(f"  {trade_group}:")
                
                for cycle in sorted(cycles, key=lambda x: x['cycle_start_time']):
                    start_time = cycle['cycle_start_time'].strftime('%m-%d %H:%M')
                    end_time = cycle['cycle_end_time'].strftime('%m-%d %H:%M')
                    duration_str = f"{cycle['duration_hours']:.1f}h"
                    
                    if self.report_type == 'HISTORY':
                        output_lines.append(f"    {cycle['cycle_id']}: {start_time} -> {end_time} ({duration_str}) "
                                          f"{cycle['type']} {cycle['total_trades']}T ${cycle['total_profit']:.2f}")
                    else:
                        output_lines.append(f"  {cycle['cycle_id']}: {start_time} -> {end_time} ({duration_str}) "
                                          f"{cycle['type']} {cycle['total_trades']}T ${cycle['total_profit']:.2f}")
        
        output_lines.append("="*60)
        
        return "\n".join(output_lines)

def main():
    """Main execution function"""
    import sys
    
    if len(sys.argv) > 1:
        html_file = sys.argv[1]
    else:
        html_file = source_file
    
    import os
    if not os.path.exists(html_file):
        print(f"Error: HTML file '{html_file}' not found!")
        sys.exit(1)
    
    try:
        print(f"Processing: {html_file}")
        parser = CycleAwareTradingDataParser(html_file)
        parser.parse_html_streaming()  # Parse with auto-detection
        parser.process_trades()        # Process trades based on report type
        parser.identify_trade_cycles_by_group()
        print(parser.print_summary())  # Print the summary to stdout
        parser.export_cycle_data()
        print(f"\nAnalysis complete! ({parser.report_type} report)")
        
    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()
