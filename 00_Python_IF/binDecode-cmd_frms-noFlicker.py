import serial
import time
from datetime import datetime
from collections import deque
import threading
import sys
import math
from blessed import Terminal
import csv  # Add CSV module
import os
import json

def print_shrimp_art():
    print(r"""
::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::::  
   _____  _____          __  __ _____ _____    _____          ____  
  / ____|/ ____|   /\   |  \/  |  __ \_   _|  |  __ \   /\   / __ \ 
 | (___ | |       /  \  | \  / | |__) || |    | |  | | /  \ | |  | |
  \___ \| |      / /\ \ | |\/| |  ___/ | |    | |  | |/ /\ \| |  | |
  ____) | |____ / ____ \| |  | | |    _| |_   | |__| / ____ \ |__| |
 |_____/ \_____/_/  __\_\_|  |_|_|   |_____|  |_____/_/    \_\___\_\
                   |_   _|     | |           / _|                   
     _____      __   | |  _ __ | |_ ___ _ __| |_ __ _  ___ ___      
    / __\ \ /\ / /   | | | '_ \| __/ _ \ '__|  _/ _` |/ __/ _ \     
    \__ \\ V  V /   _| |_| | | | ||  __/ |  | || (_| | (_|  __/     
    |___/ \_/\_/   |_____|_| |_|\__\___|_|  |_| \__,_|\___\___|""")
    print("-" * 68)
    print("--> By Edovlo <--")
    print("\n\n")

class CLIInterface:
    # === Arduino binary protocol definitions ===
    COMMANDS = {
        "START": 0x01,
        "STOP": 0x02,
        "SET_RATE": 0x03,
        "SET_CHANNEL": 0x04,
        "STATUS": 0x05,
        "RESET": 0x06,
        "HELP": 0x07,
    }

    RESP_CODES = {
        0x01: "ACK",
        0x02: "ERR",
        0x03: "STATUS",
        0x04: "HELP",
    }

    def __init__(self, ser):
        self.ser = ser
        self.term = Terminal()
        self.running = False
        self.command_thread = None
        self.current_input = ""
        self.messages = deque(maxlen=20)  # CHANGED: Increased from 15 to 20
        self.status_data = {
            "frames": 0,
            "time": "0.0s",
            "rate": "0.0 fps",
            "buffer": "0 bytes",
            "status": "READY",
            "file": "NOT SAVING"
        }
        self.frame_count = 0
        self.start_time = time.time()
        self.waiting_for_response = False
        self.response_timeout = 3.0
        
        # Channel data storage
        self.channel_values = [0] * 8
        self.channel_timestamps = [0] * 8
        self.channel_rates = [0] * 8  # Store sampling rates per channel
        
        # Channel conversion parameters
        self.channel_expressions = ["x"] * 8  # Default: raw value
        self.channel_units = [""] * 8  # Default units
        
        # Optimized drawing state
        self.last_draw_time = 0
        self.draw_interval = 0.3
        self.force_redraw = True
        
        # State tracking for minimal updates
        self.last_messages_count = 0
        self.last_status_data = self.status_data.copy()
        self.last_input = ""
        self.last_channel_values = [0] * 8
        self.last_waiting_state = False
        self.last_terminal_size = (0, 0)
        self.initial_draw_done = False

        # FPS calculation
        self.last_frame_count = 0
        self.last_fps_time = time.time()
        self.current_fps = 0.0
        self.fps_update_interval = 0.5

    def add_message(self, message):
        """Add a message to the message display"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.messages.append(f"[{timestamp}] {message}")
        self.force_redraw = True

    def update_channel_data(self, channel_id, value, timestamp):
        """Update channel values for display"""
        if 0 <= channel_id < 8:
            self.channel_values[channel_id] = value
            self.channel_timestamps[channel_id] = timestamp

    def update_channel_rate(self, channel_id, rate_hz):
        """Update channel sampling rate"""
        if 0 <= channel_id < 8:
            self.channel_rates[channel_id] = rate_hz
            self.force_redraw = True

    def update_status(self, frame_count, buffer_size, saving_enabled, sampling_enabled=True):
        """Update the status data with correct FPS calculation"""
        current_time = time.time()
        elapsed = current_time - self.start_time

        frames_since_last_update = frame_count - self.last_frame_count
        time_since_last_update = current_time - self.last_fps_time

        if time_since_last_update >= self.fps_update_interval:
            if time_since_last_update > 0:
                self.current_fps = frames_since_last_update / time_since_last_update
            else:
                self.current_fps = 0.0
            self.last_frame_count = frame_count
            self.last_fps_time = current_time

        status = "SAMPLING" if sampling_enabled else "PAUSED"
        file_status = "SAVING" if saving_enabled else "NOT SAVING"
        
        new_status_data = {
            "frames": frame_count,
            "time": f"{elapsed:.1f}s",
            "rate": f"{self.current_fps:.1f} fps",
            "buffer": f"{buffer_size} bytes",
            "status": status,
            "file": file_status
        }
        
        if new_status_data != self.status_data:
            self.status_data = new_status_data
            self.force_redraw = True
            
        self.frame_count = frame_count

    def get_converted_value(self, channel_id):
        """Convert raw value using mathematical expression"""
        if 0 <= channel_id < 8:
            try:
                x = float(self.channel_values[channel_id])
                
                # Safe evaluation with math functions
                safe_dict = {
                    'x': x,
                    'math': math,
                    'sin': math.sin,
                    'cos': math.cos,
                    'tan': math.tan,
                    'ln': math.log,
                    'log': math.log10,
                    'log10': math.log10,
                    'exp': math.exp,
                    'sqrt': math.sqrt,
                    'pi': math.pi,
                    'e': math.e,
                    'abs': abs,
                    'round': round
                }
                safe_dict['__builtins__'] = {}
                
                # Evaluate the expression
                result = eval(self.channel_expressions[channel_id], safe_dict)
                return float(result)
                
            except Exception as e:
                # If evaluation fails, return raw value
                return float(x)
        return 0.0

    def set_conversion_params(self, channel_id, expression, unit):
        """Set conversion parameters for a channel"""
        if 0 <= channel_id < 8:
            # Test the expression with a sample value to ensure it's valid
            try:
                test_value = 1000
                safe_dict = {
                    'x': test_value,
                    'math': math,
                    'sin': math.sin,
                    'cos': math.cos,
                    'tan': math.tan,
                    'ln': math.log,
                    'log': math.log10,
                    'log10': math.log10,
                    'exp': math.exp,
                    'sqrt': math.sqrt,
                    'pi': math.pi,
                    'e': math.e,
                    'abs': abs,
                    'round': round
                }
                safe_dict['__builtins__'] = {}
                result = eval(expression, safe_dict)
                
                self.channel_expressions[channel_id] = expression
                self.channel_units[channel_id] = unit
                self.add_message(f"Channel {channel_id} conversion: {expression} [{unit}]")
                self.force_redraw = True
                return True
            except Exception as e:
                self.add_message(f"Error in expression: {e}")
                return False
        return False

    def get_conversion_params(self, channel_id):
        """Get conversion parameters for a channel"""
        if 0 <= channel_id < 8:
            return self.channel_expressions[channel_id], self.channel_units[channel_id]
        return "x", ""

    def is_channel_converted(self, channel_id):
        """Check if a channel has non-default conversion (not 'x' or has unit)"""
        if 0 <= channel_id < 8:
            return self.channel_expressions[channel_id] != "x" or self.channel_units[channel_id] != ""
        return False

    def save_configuration(self, filename):
        """Save current configuration to a JSON file"""
        try:
            config = {
                "channel_expressions": self.channel_expressions,
                "channel_units": self.channel_units,
                "channel_rates": self.channel_rates,
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
            
            with open(filename, 'w') as f:
                json.dump(config, f, indent=2)
            
            self.add_message(f"Configuration saved to {filename}")
            return True
            
        except Exception as e:
            self.add_message(f"Error saving configuration: {e}")
            return False

    def load_configuration(self, filename):
        """Load configuration from a JSON file"""
        try:
            if not os.path.exists(filename):
                self.add_message(f"Configuration file {filename} not found")
                return False
            
            with open(filename, 'r') as f:
                config = json.load(f)
            
            # Validate configuration structure
            required_keys = ["channel_expressions", "channel_units", "channel_rates"]
            if not all(key in config for key in required_keys):
                self.add_message("Invalid configuration file format")
                return False
            
            # Apply configuration
            for i in range(8):
                if i < len(config["channel_expressions"]):
                    self.channel_expressions[i] = config["channel_expressions"][i]
                if i < len(config["channel_units"]):
                    self.channel_units[i] = config["channel_units"][i]
                if i < len(config["channel_rates"]):
                    self.channel_rates[i] = config["channel_rates"][i]
                    
                    # Send rate command to Arduino if rate is set
                    if self.channel_rates[i] > 0:
                        self.send_command(f"RATE {i},{self.channel_rates[i]}")
            
            self.add_message(f"Configuration loaded from {filename}")
            self.force_redraw = True
            return True
            
        except Exception as e:
            self.add_message(f"Error loading configuration: {e}")
            return False

    def _needs_redraw(self):
        """Check if we actually need to redraw anything"""
        current_time = time.time()
        
        if (not self.initial_draw_done or 
            self.term.width != self.last_terminal_size[0] or 
            self.term.height != self.last_terminal_size[1]):
            return True
            
        if current_time - self.last_draw_time < self.draw_interval:
            return False
            
        if (self.force_redraw or
            len(self.messages) != self.last_messages_count or
            self.status_data != self.last_status_data or
            self.current_input != self.last_input or
            self.channel_values != self.last_channel_values or
            self.waiting_for_response != self.last_waiting_state):
            return True
            
        return False

    def draw_interface(self):
        """Draw the complete CLI interface with minimal flickering"""
        if not self._needs_redraw():
            return
            
        current_time = time.time()
        self.last_draw_time = current_time
        self.force_redraw = False
        
        # Clear the entire terminal and reset cursor
        print(self.term.clear())
        self.initial_draw_done = True
        self.last_terminal_size = (self.term.width, self.term.height)
        
        total_width = self.term.width
        total_height = self.term.height
        
        # === MODIFIED LAYOUT - Reduced spacing ===
        messages_start_y = 2  # CHANGED: Moved up from 4 to 2
        messages_height = max(1, total_height - 6)  # CHANGED: Reduced from -8 to -6 (less space below)
        channel_box_width = min(45, total_width - 20)
        channel_start_x = max(0, total_width - channel_box_width)
        command_box_y = max(0, total_height - 3)
        banner_start_y = max(0, total_height - 5)
        
        # CHANGED: Calculate dynamic spacing based on content
        # Find the actual bottom of content (messages or channels, whichever is lower)
        messages_bottom = messages_start_y + min(len(self.messages), messages_height - 2) + 2
        
        # Calculate channel box height needed
        converted_channels = [ch for ch in range(8) if self.is_channel_converted(ch)]
        channel_header_lines = 3
        channel_value_lines = 8
        conversion_lines = 3 + len(converted_channels) if converted_channels else 0
        channel_total_height = channel_header_lines + channel_value_lines + conversion_lines
        channel_bottom = messages_start_y + channel_total_height
        
        # Use the maximum bottom position of messages or channels
        content_bottom = max(messages_bottom, channel_bottom)
        
        # CHANGED: Reduce gap between content and banner/command line
        # If there's enough space, place banner closer to content
        if content_bottom + 2 < total_height - 5:
            banner_start_y = content_bottom + 1  # Only 1 line gap instead of more
            command_box_y = banner_start_y + 3
        
        if banner_start_y < 0:
            banner_start_y = 0
        if command_box_y < 0:
            command_box_y = 0
            
        # Draw all components
        self._draw_messages_area(0, messages_start_y, channel_start_x, messages_height)
        self._draw_channel_box(channel_start_x, messages_start_y, channel_box_width, messages_height)
        
        if banner_start_y < total_height and banner_start_y >= 0:
            self._draw_status_banner(0, banner_start_y, total_width)
        
        if command_box_y < total_height and command_box_y >= 0:
            self._draw_command_box(0, command_box_y, total_width)
        
        # Update state tracking
        self.last_messages_count = len(self.messages)
        self.last_status_data = self.status_data.copy()
        self.last_input = self.current_input
        self.last_channel_values = self.channel_values.copy()
        self.last_waiting_state = self.waiting_for_response
        self.last_terminal_size = (self.term.width, self.term.height)

    def _draw_messages_area(self, x, y, width, height):
        """Draw messages area on the left side"""
        if width <= 0 or height <= 0:
            return
            
        with self.term.location(x, y):
            print("MESSAGES:")  # Removed bold
        with self.term.location(x, y + 1):
            print("─" * min(width, self.term.width - x))
        
        messages_to_show = min(len(self.messages), height - 2)
        for i, msg_idx in enumerate(range(-messages_to_show, 0)):
            line_pos = y + 2 + i
            if line_pos < y + height and line_pos < self.term.height and abs(msg_idx) <= len(self.messages):
                message = self.messages[msg_idx]
                if len(message) > width:
                    message = message[:width - 3] + "..."
                with self.term.location(x, line_pos):
                    print(message)

    def _draw_channel_box(self, x, y, width, height):
        """Draw channel values box on the right side - WITH CONVERSION INFO"""
        if width <= 0 or height <= 0 or x >= self.term.width:
            return
            
        # Calculate available space
        header_lines = 3  # top border, title, separator
        channel_lines = 8  # fixed 8 channels
        conversion_lines = 0
        
        # Count how many channels have conversions
        converted_channels = []
        for ch in range(8):
            if self.is_channel_converted(ch):
                converted_channels.append(ch)
        
        if converted_channels:
            conversion_lines = 2 + len(converted_channels)  # header + separator + channels
        
        total_needed_height = header_lines + channel_lines + conversion_lines
        
        # Draw top border
        border_top = "┌" + "─" * (width - 2) + "┐"
        with self.term.location(x, y):
            print(border_top)
        
        # Draw title
        title = "CHANNELS"
        with self.term.location(x + (width - len(title)) // 2, y + 1):
            print(self.term.bold(title))
        
        # Draw separator
        with self.term.location(x, y + 2):
            print("├" + "─" * (width - 2) + "┤")
        
        # Calculate maximum content length for alignment
        max_content_length = 0
        channel_lines_content = []
        
        for i in range(8):
            value = self.channel_values[i]
            timestamp = self.channel_timestamps[i]
            time_str = f"{timestamp:.1f}s" if timestamp > 0 else "---"
            
            # Get converted value and unit
            converted = self.get_converted_value(i)
            unit = self.channel_units[i]
            
            # Build content without timestamp
            if self.channel_expressions[i] != "x" or unit:
                # Converted channel
                content = f"Ch{i}: {value:4d} -> {converted:7.2f}{unit}"
            else:
                # Raw channel
                content = f"Ch{i}: {value:4d} raw"
            
            channel_lines_content.append((content, time_str))
            max_content_length = max(max_content_length, len(content))
        
        # Draw channel values with dynamic spacing for alignment
        for i in range(8):
            line_pos = y + 3 + i
            if line_pos < y + height and line_pos < self.term.height:
                content, time_str = channel_lines_content[i]
                
                # Calculate dynamic padding to align timestamps
                padding_needed = max_content_length - len(content)
                dynamic_padding = " " * padding_needed
                
                channel_line = f"│{content}{dynamic_padding} {time_str:>6}│"
                
                # Ensure it fits in width
                if len(channel_line) > width:
                    channel_line = channel_line[:width]
                else:
                    channel_line = channel_line.ljust(width)
                
                with self.term.location(x, line_pos):
                    print(channel_line)
        
        # Draw conversion expressions section if there are converted channels and space
        conversion_start = y + 3 + 8
        
        if converted_channels and conversion_start + 3 < y + height and conversion_start + 3 < self.term.height:
            # Draw separator
            with self.term.location(x, conversion_start):
                print("├" + "─" * (width - 2) + "┤")
            
            # Draw conversion header
            conv_title = "CONVERSIONS"
            with self.term.location(x + (width - len(conv_title)) // 2, conversion_start + 1):
                print(self.term.bold(conv_title))
            
            # Draw conversion expressions
            for idx, ch in enumerate(converted_channels):
                line_pos = conversion_start + 2 + idx
                if line_pos < y + height and line_pos < self.term.height:
                    expr, unit = self.get_conversion_params(ch)
                    # Truncate long expressions
                    display_expr = expr
                    max_expr_len = width - 10
                    if len(display_expr) > max_expr_len:
                        display_expr = display_expr[:max_expr_len-3] + "..."
                    
                    conv_line = f"│{ch}:{display_expr} [{unit}]".ljust(width - 1) + "│"
                    with self.term.location(x, line_pos):
                        print(conv_line)
            
            # Update bottom position
            bottom_pos = conversion_start + 2 + len(converted_channels)
        else:
            # Not enough space for conversion expressions
            bottom_pos = y + 3 + 8
        
        # Draw bottom border
        if bottom_pos < y + height and bottom_pos < self.term.height:
            border_bottom = "└" + "─" * (width - 2) + "┘"
            with self.term.location(x, bottom_pos):
                print(border_bottom)

    def _draw_command_box(self, x, y, width):
        """Draw command input box at the bottom with thin border"""
        if width <= 0 or y >= self.term.height:
            return
            
        # Draw top border of command box
        border_top = "┌" + "─" * (width - 2) + "┐"
        with self.term.location(x, y):
            print(border_top)
        
        # Draw command input line inside box - CHANGED PROMPT
        prompt = "Scampi DAQ> "  # Changed from "SCAMPI> "
        input_display = prompt + self.current_input + self.term.blink("_")
        
        if len(input_display) > width - 4:
            input_display = input_display[:width - 7] + "..."
        
        command_line = "│ " + input_display.ljust(width - 4) + " │"
        with self.term.location(x, y + 1):
            print(command_line)
        
        # Draw bottom border of command box
        border_bottom = "└" + "─" * (width - 2) + "┘"
        with self.term.location(x, y + 2):
            print(border_bottom)

    def _draw_status_banner(self, x, y, width):
        """Draw status banner above command line - COMPACT FORMAT WITH THINNER LINES"""
        if width <= 0 or y >= self.term.height:
            return
            
        # Compact status format
        banner_text = (
            f"RX-frame:{self.status_data['frames']} | "
            f"Time:{self.status_data['time']} | "
            f"Frame-Rate:{self.status_data['rate']} | "
            f"Buffer:{self.status_data['buffer']} | "
            f"Samplig:{self.status_data['status']} | "
            f"File:{self.status_data['file']}"
        )
        
        if self.waiting_for_response:
            banner_text += " | WAIT"
        
        max_banner_length = width - 6
        if len(banner_text) > max_banner_length:
            banner_text = banner_text[:max_banner_length - 3] + "..."
        
        # THINNER LINES: Using single-line box characters
        banner_top = "┌" + "─" * (width - 2) + "┐"
        banner_content = "│ " + banner_text.ljust(width - 4) + " │"
        banner_bottom = "└" + "─" * (width - 2) + "┘"
        
        # Clear the banner area - 3 lines
        for i in range(3):
            banner_y = y + i
            if 0 <= banner_y < self.term.height:
                with self.term.location(x, banner_y):
                    print(" " * width)
        
        # Draw banner - 3 lines with thinner borders
        if y < self.term.height:
            with self.term.location(x, y):
                print(banner_top)
        if y + 1 < self.term.height:
            with self.term.location(x, y + 1):
                print(banner_content)
        if y + 2 < self.term.height:
            with self.term.location(x, y + 2):
                print(banner_bottom)

    def _handle_special_key(self, key):
        """Handle special keyboard sequences"""
        if key.name == 'KEY_ENTER':
            self._execute_command(self.current_input)
            self.current_input = ""
            self.force_redraw = True
            return True
        elif key.name == 'KEY_BACKSPACE':
            if self.current_input:
                self.current_input = self.current_input[:-1]
                self.force_redraw = True
            return True
        elif key.name == 'KEY_ESCAPE':
            self.running = False
            return True
        return False

    def _interface_loop(self):
        """Main interface loop with optimized updates"""
        with self.term.cbreak(), self.term.hidden_cursor():
            while self.running:
                try:
                    if not self.waiting_for_response:
                        key = self.term.inkey(timeout=0.15)
                        if key:
                            if key.is_sequence:
                                if self._handle_special_key(key):
                                    pass
                            else:
                                self.current_input += key
                                self.force_redraw = True

                    self.draw_interface()

                except Exception as e:
                    if "Interface error" not in str(e):
                        self.add_message(f"Interface error: {e}")
                    time.sleep(0.05)

    def start_interface(self):
        self.running = True
        self.command_thread = threading.Thread(target=self._interface_loop)
        self.command_thread.daemon = True
        self.command_thread.start()
        self.add_message("CLI interface started. Type 'help' for commands.")

    def stop_interface(self):
        self.running = False
        if self.command_thread:
            self.command_thread.join(timeout=1.0)

    def _execute_command(self, command):
        if not command.strip():
            return
        cmd = command.strip().lower()
        self.add_message(f"> {command}")

        if cmd == 'help':
            self.messages.clear()  # CHANGED: Clear messages before showing help
            self._show_help()
        elif cmd == 'help_convert':
            self.messages.clear()  # CHANGED: Clear messages before showing conversion help
            self._show_conversion_help()
        elif cmd == 'status':
            self.send_command("STATUS")
        elif cmd == 'start':
            self.send_command("START")
        elif cmd == 'stop':
            self.send_command("STOP")
        elif cmd == 'reset':
            self.send_command("RESET")
        elif cmd.startswith('rate'):
            self._handle_rate_command(command)
        elif cmd.startswith('channel'):
            self.send_command(command.upper())
        elif cmd.startswith('convert'):
            self._handle_conversion_command(command)
        elif cmd == 'clear':
            self.messages.clear()
            self.add_message("Message history cleared")
        elif cmd.startswith('saveconfig'):
            self._handle_save_config(command)
        elif cmd.startswith('loadconfig'):
            self._handle_load_config(command)
        elif cmd in ['quit', 'exit']:
            self.running = False
            self.add_message("Exiting CLI interface")
        else:
            self.add_message(f"Unknown command: {command}. Type 'help' for available commands.")

    def _show_conversion_help(self):
        """Show detailed help for math conversion functions - NEW METHOD"""
        help_lines = [
            "=== MATH CONVERSION HELP ===",
            "Usage: convert <channel> [expression] [unit]",
            "",
            "Examples:",
            "  convert 0                     - Show current conversion for channel 0",
            "  convert 0 reset               - Reset channel 0 to raw values",
            "  convert 0 \"0.1*x\" V          - Linear scaling (0.1 * raw)",
            "  convert 0 \"0.005*x - 2.5\" mA - Linear with offset",
            "  convert 0 \"x*3.3/4095\" V     - ADC to voltage (3.3V reference)",
            "  convert 0 \"100*sin(x/100)\"   - Mathematical function",
            "",
            "Available Math Functions:",
            "  Basic: +, -, *, /, ** (power), // (floor division)",
            "  Trig: sin(x), cos(x), tan(x), asin(x), acos(x), atan(x)",
            "  Log/Exp: ln(x), log(x), log10(x), exp(x)",
            "  Other: sqrt(x), abs(x), round(x)",
            "  Constants: pi, e",
            "",
            "Unit Examples: V, mV, A, mA, deg, rad, %, kPa, etc.",
            "",
            "Note: Use 'x' as the variable for raw ADC value (0-4095)"
        ]
        
        # Clear messages and show conversion help
        for line in help_lines:
            self.add_message(line)

    def _handle_save_config(self, command):
        """Handle configuration saving"""
        parts = command.split()
        if len(parts) < 2:
            # Use default filename
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"scampi_config_{timestamp}.json"
        else:
            filename = parts[1]
            if not filename.endswith('.json'):
                filename += '.json'
        
        self.save_configuration(filename)

    def _handle_load_config(self, command):
        """Handle configuration loading"""
        parts = command.split()
        if len(parts) < 2:
            self.add_message("Usage: loadconfig <filename>")
            return
        
        filename = parts[1]
        if not filename.endswith('.json'):
            filename += '.json'
        
        self.load_configuration(filename)

    def _handle_rate_command(self, command):
        """Handle rate command and update channel rates"""
        try:
            parts = command.split()
            if len(parts) < 2:
                self.add_message("Usage: rate <channel>,<rate_hz>")
                return
                
            channel_rate = parts[1].split(',')
            if len(channel_rate) != 2:
                self.add_message("Usage: rate <channel>,<rate_hz>")
                return
                
            channel = int(channel_rate[0])
            rate_hz = int(channel_rate[1])
            
            if 0 <= channel <= 7:
                self.update_channel_rate(channel, rate_hz)
                self.send_command(command.upper())
            else:
                self.add_message("Error: Channel must be between 0 and 7")
                
        except (ValueError, IndexError) as e:
            self.add_message(f"Error in rate command: {e}")

    def _handle_conversion_command(self, command):
        """Handle conversion parameter configuration"""
        try:
            parts = command.split()
            if len(parts) < 2:
                self.add_message("Usage: convert <channel> [expression] [unit]")
                self.add_message("Examples:")
                self.add_message("  convert 0                          - Show current conversion")
                self.add_message("  convert 0 \"0.1*x\" V              - Linear conversion")
                self.add_message("  convert 0 \"0.005*x - 2.5\" mA     - Linear with offset")
                self.add_message("  convert 0 \"x*3.3/4095\" V         - ADC to voltage")
                self.add_message("  convert 0 \"100*sin(x/100)\" deg   - Mathematical function")
                self.add_message("  convert 0 reset                    - Reset to raw values")
                self.add_message("Type 'help_convert' for detailed math conversion help")
                return
            
            channel = int(parts[1])
            if not (0 <= channel <= 7):
                self.add_message("Error: Channel must be between 0 and 7")
                return
            
            if len(parts) == 2:
                expr, unit = self.get_conversion_params(channel)
                self.add_message(f"Channel {channel}: {expr} [{unit}]")
                return
            
            if parts[2].lower() == 'reset':
                self.set_conversion_params(channel, "x", "")
                return
            
            if len(parts) > 3:
                if len(parts[-1]) <= 6 and not any(op in parts[-1] for op in ['+', '-', '*', '/', '(', ')']):
                    unit = parts[-1]
                    expression = ' '.join(parts[2:-1])
                else:
                    unit = ""
                    expression = ' '.join(parts[2:])
            else:
                expression = parts[2]
                unit = ""
            
            # Remove quotes if present
            expression = expression.strip('"\'')
            
            self.set_conversion_params(channel, expression, unit)
            
        except (ValueError, IndexError) as e:
            self.add_message(f"Error in conversion command: {e}")
            self.add_message("Usage: convert <channel> [expression] [unit]")

    def _show_help(self):
        """Show help information - COMPACT VERSION"""
        help_text = [
            "Commands: start, stop, status, reset",
            "rate CH,RATE - Set sample rate",
            "channel CH,STATE - Enable/disable",
            "convert CH [expr] [unit] - Conversion",
            "help_convert - Math conversion help",
            "saveconfig [file] - Save config",
            "loadconfig <file> - Load config",
            "clear - Clear messages",
            "help - This help",
            "quit/exit - Exit"
        ]
        
        for line in help_text:
            self.add_message(line)

    # === Binary protocol helpers ===
    def _build_frame(self, cmd_byte, p1=0x00, p2=0x00):
        return bytes([0x7E, cmd_byte, p1 & 0xFF, p2 & 0xFF, 0x55])

    def _read_binary_response(self):
        start_time = time.time()
        buf = bytearray()
        while time.time() - start_time < self.response_timeout:
            if self.ser.in_waiting:
                buf.extend(self.ser.read(self.ser.in_waiting))
                while len(buf) >= 5:
                    if buf[0] != 0x7E:
                        buf.pop(0)
                        continue
                    if len(buf) < 5:
                        break
                    msg_len = buf[3]
                    total_len = 5 + msg_len
                    if len(buf) < total_len:
                        break
                    if buf[total_len - 1] != 0x55:
                        buf.pop(0)
                        continue
                    frame = bytes(buf[:total_len])
                    del buf[:total_len]
                    orig_cmd = frame[1]
                    resp_code = frame[2]
                    msg_bytes = frame[4:-1]
                    msg_txt = msg_bytes.decode(errors="ignore") if msg_bytes else ""
                    return f"Resp to {orig_cmd:02X}: {self.RESP_CODES.get(resp_code,'?')} {msg_txt}"
            time.sleep(0.01)
        return "Error: No binary response (timeout)"

    def send_command(self, command):
        """Send binary command to Arduino"""
        try:
            self.waiting_for_response = True
            self.force_redraw = True
            self.add_message(f"Sending command: {command}")

            tokens = command.strip().upper().split()
            if tokens[0] == "START":
                frame = self._build_frame(self.COMMANDS["START"])
            elif tokens[0] == "STOP":
                frame = self._build_frame(self.COMMANDS["STOP"])
            elif tokens[0] == "RESET":
                frame = self._build_frame(self.COMMANDS["RESET"])
            elif tokens[0] == "STATUS":
                frame = self._build_frame(self.COMMANDS["STATUS"])
            elif tokens[0] == "HELP":
                frame = self._build_frame(self.COMMANDS["HELP"])
            elif tokens[0] == "RATE":
                ch, hz = tokens[1].split(",")
                rate10 = int(int(hz)//10)
                frame = self._build_frame(self.COMMANDS["SET_RATE"], int(ch), rate10)
            elif tokens[0] == "CHANNEL":
                ch, st = tokens[1].split(",")
                frame = self._build_frame(self.COMMANDS["SET_CHANNEL"], int(ch), int(st))
            else:
                self.add_message("Unknown command")
                return

            self.ser.reset_input_buffer()
            self.ser.write(frame)
            self.ser.flush()

            resp = self._read_binary_response()
            self.add_message(resp)

        except Exception as e:
            self.add_message(f"Error sending command: {e}")
        finally:
            self.waiting_for_response = False
            self.force_redraw = True


def read_serial_data_binary(port, baudrate=2000000, filename=None, save_to_file=True, config_file=None):
    # Generate two filenames: one for raw data and one for converted data
    if save_to_file and filename is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        raw_filename = f"scampi_raw_{timestamp}.csv"
        converted_filename = f"scampi_converted_{timestamp}.csv"
    elif save_to_file:
        # If a specific filename was provided, use it as base
        base_name = filename.replace('.csv', '')
        raw_filename = f"{base_name}_raw.csv"
        converted_filename = f"{base_name}_converted.csv"

    try:
        ser = serial.Serial(port, baudrate, timeout=1)
        ser.timeout = 2
        time.sleep(3)

        cli = CLIInterface(ser)
        cli.add_message(f"Connected to {port} at {baudrate} baud")

        # Load configuration file if specified
        if config_file:
            if cli.load_configuration(config_file):
                cli.add_message(f"Loaded configuration from {config_file}")
            else:
                cli.add_message(f"Failed to load configuration from {config_file}")

        raw_csv_file = None
        raw_csv_writer = None
        converted_csv_file = None
        converted_csv_writer = None
        
        if save_to_file:
            # Open both CSV files
            raw_csv_file = open(raw_filename, 'w', newline='')
            raw_csv_writer = csv.writer(raw_csv_file)
            # Write CSV header with the requested format
            raw_csv_writer.writerow(["channel-number", "timestamp", "value", "unit"])
            
            converted_csv_file = open(converted_filename, 'w', newline='')
            converted_csv_writer = csv.writer(converted_csv_file)
            # Write CSV header with the requested format
            converted_csv_writer.writerow(["channel-number", "timestamp", "value", "unit"])
            
            cli.add_message(f"Raw data: {raw_filename}")
            cli.add_message(f"Converted data: {converted_filename}")
            
            # Show which channels will be saved in converted file
            converted_channels = []
            for ch in range(8):
                if cli.is_channel_converted(ch):
                    converted_channels.append(ch)
            if converted_channels:
                cli.add_message(f"Channels in converted file: {converted_channels}")
            else:
                cli.add_message("No converted channels - converted file will be empty")
        else:
            cli.add_message("File saving: DISABLED")

        cli.start_interface()

        frame_count = 0
        buffer = bytearray()
        sampling_active = False
        last_frame_time = time.time()

        try:
            while cli.running:
                if not cli.waiting_for_response and ser.in_waiting > 0:
                    data = ser.read(ser.in_waiting)
                    buffer.extend(data)

                # Process data frames
                frames_processed = 0
                while len(buffer) >= 12:
                    if buffer[0] == 0xAA and len(buffer) >= 12:
                        frame = bytes(buffer[:12])
                        del buffer[:12]
                        try:
                            channel_id, raw_value, seconds, microseconds = parse_binary_frame(frame)
                            
                            # Update channel display in CLI
                            current_time = seconds + microseconds / 1e6
                            cli.update_channel_data(channel_id, raw_value, current_time)

                            sampling_active = True
                            last_frame_time = time.time()
                            frame_count += 1
                            frames_processed += 1

                            if save_to_file:
                                timestamp_combined = f"{seconds}.{microseconds:06d}"
                                
                                # Write ALL channels to raw CSV file (unit is empty for raw data)
                                if raw_csv_writer:
                                    raw_csv_writer.writerow([channel_id, timestamp_combined, raw_value, ""])
                                    raw_csv_file.flush()
                                
                                # Write ONLY converted channels to converted CSV file
                                if converted_csv_writer and cli.is_channel_converted(channel_id):
                                    converted_value = cli.get_converted_value(channel_id)
                                    unit = cli.channel_units[channel_id]
                                    converted_csv_writer.writerow([channel_id, timestamp_combined, converted_value, unit])
                                    converted_csv_file.flush()
                                
                        except ValueError as e:
                            cli.add_message(f"Frame parsing error: {e}")
                            continue
                    else:
                        try:
                            start_idx = buffer.index(0xAA)
                            if start_idx > 0:
                                del buffer[:start_idx]
                        except ValueError:
                            buffer.clear()
                        break

                # Update status periodically
                current_time = time.time()
                if frames_processed > 0 or current_time - last_frame_time > 0.5:
                    if current_time - last_frame_time > 2:
                        sampling_active = False

                    cli.update_status(frame_count, len(buffer), save_to_file, sampling_active)

                time.sleep(0.01)

        except KeyboardInterrupt:
            cli.add_message("Stopped by user")

        finally:
            cli.stop_interface()
            if raw_csv_file:
                raw_csv_file.close()
            if converted_csv_file:
                converted_csv_file.close()

    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        if 'ser' in locals() and ser.is_open:
            ser.close()


def parse_binary_frame(frame_data):
    if len(frame_data) != 12 or frame_data[0] != 0xAA:
        raise ValueError("Invalid frame")

    channel_id = frame_data[1]
    value = (frame_data[2] << 8) | frame_data[3]
    seconds = (frame_data[4] << 24) | (frame_data[5] << 16) | (frame_data[6] << 8) | frame_data[7]
    microseconds = (frame_data[8] << 24) | (frame_data[9] << 16) | (frame_data[10] << 8) | frame_data[11]

    return channel_id, value, seconds, microseconds


def list_serial_ports():
    import serial.tools.list_ports
    ports = serial.tools.list_ports.comports()
    available_ports = []
    for port, desc, hwid in sorted(ports):
        print(f"  {port}: {desc}")
        available_ports.append(port)
    return available_ports


def get_valid_com_port():
    """Get a valid COM port from user with validation"""
    while True:
        available_ports = list_serial_ports()
        print()
        port = input("Enter COM port (e.g., COM3): ").strip()
        
        if not port:
            print("Please enter a COM port.\n")
            continue
            
        if port in available_ports:
            return port
        else:
            print(f"\n❌ Error: Port '{port}' not found in available ports.")
            print("Please choose from the available ports listed above.\n")
            retry = input("Press Enter to try again or 'q' to quit: ").strip().lower()
            if retry == 'q':
                return None


def get_user_choice(prompt, default='y'):
    """Get user choice with proper input handling"""
    try:
        # Use readline if available for better input handling
        try:
            import readline
        except ImportError:
            pass
            
        while True:
            choice = input(prompt).strip().lower()
            if choice == '':
                return default == 'y'
            if choice in ['y', 'yes', '1', 'n', 'no', '0']:
                return choice in ['y', 'yes', '1']
            print("Please enter 'y' or 'n'")
    except (EOFError, KeyboardInterrupt):
        print("\nInput cancelled.")
        return False


def get_config_file():
    """Get configuration file from user"""
    config_file = input("Load configuration file (leave empty for none): ").strip()
    if config_file and not os.path.exists(config_file):
        print(f"Configuration file '{config_file}' not found.")
        return None
    return config_file if config_file else None


def setup_initial_input():
    """Setup for initial user input before blessed terminal takes over"""
    # Ensure we're in a clean state for input
    sys.stdout.flush()
    sys.stderr.flush()


if __name__ == "__main__":
    try:
        import blessed
    except ImportError:
        print("Error: The 'blessed' package is required for the CLI interface.")
        print("Install it with: pip install blessed")
        sys.exit(1)

    # Setup for clean input before blessed terminal
    setup_initial_input()
    
    print_shrimp_art()
    print("Available serial ports:")
    port = get_valid_com_port()
    
    if port is None:
        print("Exiting...")
        sys.exit(0)

    # Ask for configuration file
    config_file = get_config_file()

    save_to_file = get_user_choice("\nSave data to CSV files? (Y/n): ", 'y')

    print("\nStarting SCAMPI DAQ system...")
    read_serial_data_binary(port, save_to_file=save_to_file, config_file=config_file)