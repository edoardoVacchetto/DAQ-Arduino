import serial
import time
from datetime import datetime
from collections import deque
import threading
import sys
import math
from blessed import Terminal
import csv  # Add CSV module

def print_shrimp_art():
    """Print simpler shrimp ASCII art"""
    print(r"""
      _.-''''-._
    .'          '.
   /   O      O   \
  :                :
  |                | 
  : ',          ,' :
   \  '-......-'  /
    '.          .'
      '-......-'
    """)
    print("🦐 SCAMPI DAQ System - Software Interface 🦐")
    print("-" * 80)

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
        self.messages = deque(maxlen=10)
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
        
        # Calculate layout positions - FIXED: Start from top
        messages_start_y = 0
        messages_height = max(1, total_height - 6)
        channel_box_width = 45
        channel_start_x = max(0, total_width - channel_box_width)
        input_line_y = max(0, total_height - 5)
        banner_start_y = max(0, total_height - 3)
        
        if banner_start_y < 0:
            banner_start_y = 0
        if input_line_y < 0:
            input_line_y = 0
            
        # Draw all components
        self._draw_messages_area(0, messages_start_y, channel_start_x, messages_height)
        self._draw_channel_box(channel_start_x, messages_start_y, channel_box_width, messages_height)
        
        if input_line_y < total_height and input_line_y >= 0:
            self._draw_input_line(0, input_line_y, channel_start_x)
        
        if banner_start_y < total_height and banner_start_y >= 0:
            self._draw_status_banner(0, banner_start_y, total_width)
        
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
            print(self.term.bold("MESSAGES:"))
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
        """Draw channel values box on the right side"""
        if width <= 0 or height <= 0 or x >= self.term.width:
            return
            
        # Calculate available space
        header_lines = 3  # top border, title, separator
        channel_lines = 8  # fixed 8 channels
        bottom_border_lines = 1
        
        # Calculate space for conversion expressions
        conversion_header_lines = 2  # separator + title
        available_conversion_lines = height - header_lines - channel_lines - bottom_border_lines - conversion_header_lines
        
        # Draw top border
        border_top = "┌" + "─" * (width - 2) + "┐"
        with self.term.location(x, y):
            print(border_top)
        
        # Draw title
        title = "CHANNEL VALUES"
        with self.term.location(x + (width - len(title)) // 2, y + 1):
            print(self.term.bold(title))
        
        # Draw separator
        with self.term.location(x, y + 2):
            print("├" + "─" * (width - 2) + "┤")
        
        # Draw channel values with sampling rates
        for i in range(8):
            line_pos = y + 3 + i
            if line_pos < y + height and line_pos < self.term.height:
                value = self.channel_values[i]
                timestamp = self.channel_timestamps[i]
                time_str = f"{timestamp:.1f}s" if timestamp > 0 else "---"
                
                # Get converted value and unit
                converted = self.get_converted_value(i)
                unit = self.channel_units[i]
                
                # Add sampling rate information
                rate = self.channel_rates[i]
                rate_str = f"@{rate}Hz" if rate > 0 else ""
                
                # Show conversion if expression is not default OR unit is set
                if self.channel_expressions[i] != "x" or unit:
                    channel_line = f"│ Ch {i}: {value:4d} → {converted:7.2f} {unit} {rate_str}"
                else:
                    channel_line = f"│ Ch {i}: {value:4d} {rate_str}"
                
                # Trim to fit width and add timestamp
                max_len = width - 12
                if len(channel_line) > max_len:
                    channel_line = channel_line[:max_len]
                channel_line = channel_line.ljust(width - 10) + f"@{time_str:>7} │"
                
                with self.term.location(x, line_pos):
                    print(channel_line)
        
        # Draw conversion expressions section - FIXED: Always draw if there's space
        conversion_start = y + 3 + 8
        
        # Only draw if we have at least 4 lines available for conversion section
        if conversion_start + 4 < y + height and conversion_start + 4 < self.term.height:
            # Draw separator
            with self.term.location(x, conversion_start):
                print("├" + "─" * (width - 2) + "┤")
            
            # Draw conversion header
            with self.term.location(x + 2, conversion_start + 1):
                print(self.term.bold("Conversion Expressions:"))
            
            # Show conversion expressions for all channels that have custom expressions
            conversion_lines_used = 0
            for ch in range(8):
                expr, unit = self.get_conversion_params(ch)
                if expr != "x" or unit:
                    line_pos = conversion_start + 2 + conversion_lines_used
                    if line_pos < y + height - 1 and line_pos < self.term.height - 1:
                        display_expr = expr
                        max_expr_len = width - 15
                        if len(display_expr) > max_expr_len:
                            display_expr = display_expr[:max_expr_len-3] + "..."
                        
                        conv_info = f"│ Ch {ch}: {display_expr} [{unit}]".ljust(width - 1) + "│"
                        with self.term.location(x, line_pos):
                            print(conv_info)
                        conversion_lines_used += 1
            
            # Draw math functions help if space allows
            if conversion_start + 2 + conversion_lines_used + 1 < y + height - 1:
                line_pos = conversion_start + 2 + conversion_lines_used
                if line_pos < self.term.height - 1:
                    math_info = "│ math: sin, cos, tan, ln, log, exp, sqrt".ljust(width - 1) + "│"
                    with self.term.location(x, line_pos):
                        print(math_info)
                    conversion_lines_used += 1
            
            # Update bottom position
            bottom_pos = conversion_start + 2 + conversion_lines_used
        else:
            # Not enough space for conversion expressions
            bottom_pos = y + 3 + 8
        
        # Draw bottom border - FIXED: Always at fixed position
        if bottom_pos < y + height and bottom_pos < self.term.height:
            border_bottom = "└" + "─" * (width - 2) + "┘"
            with self.term.location(x, bottom_pos):
                print(border_bottom)

    def _draw_input_line(self, x, y, width):
        """Draw command input line - FIXED POSITION"""
        if width <= 0 or y >= self.term.height:
            return
            
        prompt = "SCAMPI> "
        input_display = prompt + self.current_input + self.term.blink("_")
        
        if len(input_display) > width:
            input_display = input_display[:width]
        else:
            input_display = input_display.ljust(width)
        
        with self.term.location(x, y):
            print(" " * width)
        
        with self.term.location(x, y):
            print(input_display)

    def _draw_status_banner(self, x, y, width):
        """Draw status banner at the bottom - FIXED POSITION"""
        if width <= 0 or y >= self.term.height:
            return
            
        banner_text = (
            f"Frames: {self.status_data['frames']} | "
            f"Time: {self.status_data['time']} | "
            f"Rate: {self.status_data['rate']} | "
            f"Buffer: {self.status_data['buffer']} | "
            f"Status: {self.status_data['status']} | "
            f"File: {self.status_data['file']}"
        )
        
        if self.waiting_for_response:
            banner_text += " | WAITING FOR RESPONSE"
        
        max_banner_length = width - 6
        if len(banner_text) > max_banner_length:
            banner_text = banner_text[:max_banner_length - 3] + "..."
        
        banner_line = "╠" + "═" * (width - 2) + "╣"
        banner_content = "║ " + banner_text.ljust(width - 4) + " ║"
        banner_bottom = "╚" + "═" * (width - 2) + "╝"
        
        # Clear the banner area
        for i in range(3):
            banner_y = y + i
            if 0 <= banner_y < self.term.height:
                with self.term.location(x, banner_y):
                    print(" " * width)
        
        # Draw banner
        if y < self.term.height:
            with self.term.location(x, y):
                print(banner_line)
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
                    time.sleep(0.1)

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
            self._show_help()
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
        elif cmd in ['quit', 'exit']:
            self.running = False
            self.add_message("Exiting CLI interface")
        else:
            self.add_message(f"Unknown command: {command}. Type 'help' for available commands.")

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
        """Show help information"""
        help_text = [
            "Available Commands:",
            "  start       - Start data acquisition",
            "  stop        - Stop data acquisition", 
            "  status      - Get system status",
            "  reset       - Reset timestamp and counters",
            "  rate CH,RATE- Set sample rate (e.g., 'rate 0,1000')",
            "  channel CH,STATE - Enable/disable channel",
            "  convert     - Configure value conversion",
            "    convert CH                    - Show current conversion",
            "    convert CH \"expr\" [unit]     - Set conversion expression",
            "    convert CH reset              - Reset to raw values",
            "  clear       - Clear message history",
            "  help        - Show this help",
            "  quit/exit   - Exit CLI interface",
            "",
            "Conversion Examples:",
            "  convert 0 \"0.1*x\" V           - Linear scaling",
            "  convert 0 \"x*3.3/4095\" V      - ADC to voltage (3.3V ref)",
            "  convert 0 \"100*sin(x/100)\" deg- Mathematical function",
            "  convert 0 \"x**2\"              - Square of raw value",
            "  convert 0 \"ln(x+1)\"           - Natural logarithm",
            "  convert 0 \"log(x+1)\"          - Base-10 logarithm",
            "",
            "Available Math Functions:",
            "  ln(x)    - Natural logarithm (base e)",
            "  log(x)   - Base-10 logarithm",
            "  log10(x) - Base-10 logarithm",
            "  exp(x)   - Exponential function (e^x)",
            "  sin(x), cos(x), tan(x) - Trigonometric",
            "  sqrt(x)  - Square root",
            "  pi, e    - Mathematical constants",
            "  abs(x)   - Absolute value",
            "  round(x) - Round to nearest integer"
        ]
        
        self.messages.clear()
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


def read_serial_data_binary(port, baudrate=2000000, filename=None, save_to_file=True):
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

    save_to_file = get_user_choice("\nSave data to CSV files? (Y/n): ", 'y')

    print("\nStarting SCAMPI DAQ system...")
    read_serial_data_binary(port, save_to_file=save_to_file)