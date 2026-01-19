import serial
import time
import struct
from datetime import datetime
import matplotlib.pyplot as plt
import matplotlib.animation as animation
from collections import deque
import numpy as np
import threading
import os
import sys
from blessed import Terminal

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
    def __init__(self, ser):
        self.ser = ser
        self.term = Terminal()
        self.running = False
        self.command_thread = None
        self.current_input = ""
        self.messages = deque(maxlen=10)
        self.status_line = "Ready"
        self.frame_count = 0
        self.start_time = time.time()
        self.waiting_for_response = False
        self.response_timeout = 3.0
        
        # FPS calculation variables
        self.last_frame_count = 0
        self.last_fps_time = time.time()
        self.current_fps = 0.0
        self.fps_update_interval = 0.5  # Update FPS every 0.5 seconds
        
    def add_message(self, message):
        """Add a message to the message display"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.messages.append(f"[{timestamp}] {message}")
        
    def update_status(self, frame_count, buffer_size, saving_enabled, sampling_enabled=True):
        """Update the status line with correct FPS calculation"""
        current_time = time.time()
        elapsed = current_time - self.start_time
        
        # Calculate FPS based on frames since last update
        frames_since_last_update = frame_count - self.last_frame_count
        time_since_last_update = current_time - self.last_fps_time
        
        if time_since_last_update >= self.fps_update_interval:
            if time_since_last_update > 0:
                self.current_fps = frames_since_last_update / time_since_last_update
            else:
                self.current_fps = 0.0
            
            # Reset counters
            self.last_frame_count = frame_count
            self.last_fps_time = current_time
        
        status = "SAMPLING" if sampling_enabled else "PAUSED"
        file_status = "SAVING" if saving_enabled else "NOT SAVING"
        
        # Format the status line
        self.status_line = f"Frames: {frame_count} | Time: {elapsed:.1f}s | Rate: {self.current_fps:.1f} fps | Buffer: {buffer_size} bytes | Status: {status} | File: {file_status}"
        self.frame_count = frame_count
        
    def draw_interface(self):
        """Draw the complete CLI interface"""
        with self.term.location(0, 0):
            # Clear screen
            print(self.term.clear())
            
            # Main content area (top 80% of screen)
            content_height = self.term.height - 8
            
            # Display recent messages
            print(self.term.bold("MESSAGES:"))
            print("-" * self.term.width)
            
            # Show last messages that fit in content area
            messages_to_show = min(len(self.messages), content_height - 3)
            for i in range(-messages_to_show, 0):
                if abs(i) <= len(self.messages):
                    print(self.messages[i])
            
            # Fill remaining space
            for _ in range(content_height - messages_to_show - 3):
                print()
            
            # Separator line
            print("═" * self.term.width)
            
            # Status banner (2 lines)
            status_display = self.status_line
            if self.waiting_for_response:
                status_display += " | WAITING FOR RESPONSE"
            print(self.term.reverse(status_display))
            print(self.term.reverse(" " * self.term.width))
            
            # Command input area (2 lines)
            print("─" * self.term.width)
            prompt = "SCAMPI> "
            input_display = prompt + self.current_input + self.term.blink("_")
            print(input_display)
            
    def start_interface(self):
        """Start the CLI interface"""
        self.running = True
        self.command_thread = threading.Thread(target=self._interface_loop)
        self.command_thread.daemon = True
        self.command_thread.start()
        self.add_message("CLI interface started. Type 'help' for commands.")
        
    def stop_interface(self):
        """Stop the CLI interface"""
        self.running = False
        if self.command_thread:
            self.command_thread.join(timeout=1.0)
            
    def _interface_loop(self):
        """Main interface loop"""
        with self.term.cbreak(), self.term.hidden_cursor():
            while self.running:
                try:
                    # Draw interface
                    self.draw_interface()
                    
                    # Only accept new commands if not waiting for response
                    if not self.waiting_for_response and self.term.kbhit(0.1):
                        key = self.term.inkey()
                        
                        if key.is_sequence:
                            if key.name == 'KEY_ENTER':
                                self._execute_command(self.current_input)
                                self.current_input = ""
                            elif key.name == 'KEY_BACKSPACE':
                                self.current_input = self.current_input[:-1]
                            elif key.name == 'KEY_ESCAPE':
                                self.running = False
                        else:
                            self.current_input += key
                            
                except Exception as e:
                    self.add_message(f"Interface error: {e}")
                    time.sleep(0.1)
                    
    def _execute_command(self, command):
        """Execute a command"""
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
            self.send_command(command.upper())
        elif cmd.startswith('channel'):
            self.send_command(command.upper())
        elif cmd == 'clear':
            self.messages.clear()
            self.add_message("Message history cleared")
        elif cmd in ['quit', 'exit']:
            self.running = False
            self.add_message("Exiting CLI interface")
        else:
            self.add_message(f"Unknown command: {command}. Type 'help' for available commands.")
            
    def _show_help(self):
        """Display help in the message area"""
        help_text = [
            "Available Commands:",
            "  start       - Start data acquisition",
            "  stop        - Stop data acquisition", 
            "  status      - Get system status",
            "  reset       - Reset timestamp and counters",
            "  rate CH,RATE- Set sample rate (e.g., 'rate 0,1000')",
            "  channel CH,STATE - Enable/disable channel",
            "  clear       - Clear message history",
            "  help        - Show this help",
            "  quit/exit   - Exit CLI interface"
        ]
        
        for line in help_text:
            self.add_message(line)
            
    def send_command(self, command):
        """Send command to Arduino with proper binary data handling"""
        try:
            self.waiting_for_response = True
            self.add_message(f"Sending command: {command}")
            
            # Important: Wait a bit to ensure we're between data frames
            time.sleep(0.1)
            
            # Clear the serial input buffer completely
            self.ser.reset_input_buffer()
            
            # Send the command with newline
            self.ser.write((command + '\n').encode())
            self.ser.flush()  # Ensure command is sent
            
            # Wait for response
            response = self._read_response()
            
            if response:
                # Process response lines
                for line in response.split('\n'):
                    line = line.strip()
                    if line and not line.startswith('AA'):  # Filter out binary data
                        self.add_message(f"Arduino: {line}")
            else:
                self.add_message("Error: No response from Arduino (timeout)")
                
        except Exception as e:
            self.add_message(f"Error sending command: {str(e)}")
        finally:
            self.waiting_for_response = False
            
    def _read_response(self):
        """Read response from Arduino, filtering out binary data"""
        response = ""
        start_time = time.time()
        response_complete = False
        
        while time.time() - start_time < self.response_timeout and not response_complete:
            if self.ser.in_waiting > 0:
                # Read available data
                data = self.ser.read(self.ser.in_waiting)
                
                # Try to decode as text, ignoring binary data
                try:
                    # Convert to string, skipping non-UTF8 bytes
                    text_data = data.decode('utf-8', errors='ignore')
                    
                    if text_data:
                        response += text_data
                        
                        # Check for response completion markers
                        if any(marker in response for marker in ['CMD_ACK', 'CMD_ERR', '===', 'DAQ STATUS', 'AVAILABLE COMMANDS']):
                            # Look for the end of the response
                            if '===' in response and response.count('===') >= 2:
                                response_complete = True
                            elif 'CMD_ACK' in response or 'CMD_ERR' in response:
                                # Single-line responses
                                response_complete = True
                except:
                    # Skip binary data
                    continue
                    
            time.sleep(0.01)
        
        return response.strip()

class RealTimePlot:
    def __init__(self, max_points=1000):
        self.max_points = max_points
        self.fig, self.ax = plt.subplots(figsize=(12, 8))
        self.lines = {}
        self.data = {}
        self.colors = ['blue', 'red', 'green', 'orange', 'purple', 'brown', 'pink', 'gray']
        
        self.ax.set_xlabel('Time (seconds)')
        self.ax.set_ylabel('ADC Value')
        self.ax.set_title('SCAMPI DAQ - Real-time Data Acquisition')
        self.ax.grid(True, alpha=0.3)
        self.ax.set_ylim(0, 1024)
        
        self.start_time = time.time()
        
    def init_plot(self):
        """Initialize empty plot lines"""
        for i in range(8):
            self.data[i] = deque(maxlen=self.max_points)
            self.lines[i], = self.ax.plot([], [], 
                                         label=f'Channel {i}' if i < 4 else f'_nolegend_',
                                         color=self.colors[i % len(self.colors)],
                                         linewidth=1.5,
                                         alpha=0.8)
        
        self.ax.legend(loc='upper right', fontsize=10)
        return list(self.lines.values())
    
    def update_plot(self, frame_data):
        """Update plot with new data"""
        if not frame_data:
            return list(self.lines.values())
        
        channel_id, value, seconds, microseconds = frame_data
        current_time = seconds + microseconds / 1e6
        
        if channel_id in self.data:
            self.data[channel_id].append((current_time, value))
        
        for ch_id, line in self.lines.items():
            if self.data[ch_id]:
                times, values = zip(*self.data[ch_id])
                line.set_data(times, values)
        
        if any(self.data.values()):
            all_times = []
            for ch_data in self.data.values():
                if ch_data:
                    times, _ = zip(*ch_data)
                    all_times.extend(times)
            
            if all_times:
                current_max = max(all_times)
                self.ax.set_xlim(current_max - 10, current_max + 1)
        
        return list(self.lines.values())

def read_serial_data_binary(port, baudrate=2000000, filename=None, enable_plot=True, save_to_file=True):
    """Read binary data with enhanced CLI interface"""
    if save_to_file and filename is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"binary_data_{timestamp}.bin"
    
    text_filename = filename.replace('.bin', '.txt') if save_to_file else None
    
    rt_plot = None
    if enable_plot:
        rt_plot = RealTimePlot(max_points=2000)
        
    try:
        ser = serial.Serial(port, baudrate, timeout=1)
        # Increase timeout for better command handling
        ser.timeout = 2
        time.sleep(3)  # Give more time for Arduino to initialize
        
        # Initialize CLI interface
        cli = CLIInterface(ser)
        cli.add_message(f"Connected to {port} at {baudrate} baud")
        
        if save_to_file:
            cli.add_message(f"Binary data: {filename}")
            cli.add_message(f"Text data: {text_filename}")
        else:
            cli.add_message("File saving: DISABLED")
            
        cli.start_interface()
        
        # Initialize plot
        anim = None
        latest_frame = None
        
        if enable_plot:
            def update_func(frame):
                if latest_frame is not None:
                    return rt_plot.update_plot(latest_frame)
                return list(rt_plot.lines.values())
            
            anim = animation.FuncAnimation(
                rt_plot.fig, update_func,
                init_func=rt_plot.init_plot, interval=50, blit=True, cache_frame_data=False
            )
            plt.ion()
            plt.show(block=False)
        
        # Open files
        bin_file = open(filename, 'wb') if save_to_file else None
        txt_file = open(text_filename, 'w') if save_to_file else None
        
        # Main acquisition loop
        frame_count = 0
        buffer = bytearray()
        sampling_active = False  # Start with sampling inactive
        
        # Frame rate calculation variables
        last_frame_count = 0
        last_fps_update = time.time()
        fps = 0.0
        
        try:
            while cli.running:
                # Check plot window
                if enable_plot and not plt.fignum_exists(rt_plot.fig.number):
                    cli.add_message("Plot window closed - stopping")
                    break
                
                # Read serial data only if not waiting for command response
                if not cli.waiting_for_response and ser.in_waiting > 0:
                    data = ser.read(ser.in_waiting)
                    buffer.extend(data)
                
                # Process frames only if sampling is active and not waiting for response
                frames_processed = 0
                if sampling_active and not cli.waiting_for_response:
                    while len(buffer) >= 12:
                        # Look for frame start marker (0xAA)
                        if buffer[0] == 0xAA and len(buffer) >= 12:
                            frame = bytes(buffer[:12])
                            del buffer[:12]
                            
                            try:
                                channel_id, value, seconds, microseconds = parse_binary_frame(frame)
                                latest_frame = (channel_id, value, seconds, microseconds)
                                
                                if save_to_file:
                                    bin_file.write(frame)
                                    bin_file.flush()
                                    timestamp_str = f"{seconds}.{microseconds:06d}"
                                    txt_file.write(f"{channel_id}:{value},{timestamp_str}\n")
                                    txt_file.flush()
                                
                                frame_count += 1
                                frames_processed += 1
                            except ValueError as e:
                                cli.add_message(f"Frame parsing error: {e}")
                                continue
                        else:
                            # If first byte is not 0xAA, find the next frame start
                            try:
                                start_idx = buffer.index(0xAA)
                                if start_idx > 0:
                                    # Remove garbage bytes before frame start
                                    del buffer[:start_idx]
                            except ValueError:
                                # No frame start found, clear buffer
                                buffer.clear()
                            break
                
                # Update sampling status based on command responses
                if "Sampling started" in ''.join(cli.messages):
                    sampling_active = True
                    # Reset frame count when starting
                    frame_count = 0
                    cli.last_frame_count = 0
                    cli.last_fps_time = time.time()
                elif "Sampling stopped" in ''.join(cli.messages):
                    sampling_active = False
                
                # Update CLI status with correct FPS
                cli.update_status(frame_count, len(buffer), save_to_file, sampling_active)
                
                # Maintain plot
                if enable_plot:
                    plt.pause(0.001)
                else:
                    time.sleep(0.001)
                        
        except KeyboardInterrupt:
            cli.add_message("Stopped by user")
            
        finally:
            cli.stop_interface()
            if bin_file: 
                bin_file.close()
            if txt_file: 
                txt_file.close()
                
    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        if 'ser' in locals() and ser.is_open:
            ser.close()
        if enable_plot and anim:
            anim.event_source.stop()
            plt.ioff()
            plt.close()

def parse_binary_frame(frame_data):
    """Parse binary frame"""
    if len(frame_data) != 12 or frame_data[0] != 0xAA:
        raise ValueError("Invalid frame")
    
    channel_id = frame_data[1]
    value = (frame_data[2] << 8) | frame_data[3]
    seconds = (frame_data[4] << 24) | (frame_data[5] << 16) | (frame_data[6] << 8) | frame_data[7]
    microseconds = (frame_data[8] << 24) | (frame_data[9] << 16) | (frame_data[10] << 8) | frame_data[11]
    
    return channel_id, value, seconds, microseconds

def list_serial_ports():
    """List available serial ports"""
    import serial.tools.list_ports
    ports = serial.tools.list_ports.comports()
    for port, desc, hwid in sorted(ports):
        print(f"  {port}: {desc}")

def get_user_choice(prompt, default='y'):
    """Get yes/no input"""
    choice = input(prompt).strip().lower()
    if choice == '':
        return default == 'y'
    return choice in ['y', 'yes', '1']

if __name__ == "__main__":
    try:
        import blessed
    except ImportError:
        print("Error: The 'blessed' package is required for the CLI interface.")
        print("Install it with: pip install blessed")
        sys.exit(1)
        
    print_shrimp_art()
    print("Available serial ports:")
    list_serial_ports()
    print()
    
    port = input("Enter COM port (e.g., COM3): ").strip()
    
    enable_plot = get_user_choice("Enable real-time plotting? (Y/n): ", 'y')
    save_to_file = get_user_choice("Save data to files? (Y/n): ", 'y')
    
    print("\nStarting SCAMPI DAQ system...")
    read_serial_data_binary(port, enable_plot=enable_plot, save_to_file=save_to_file)