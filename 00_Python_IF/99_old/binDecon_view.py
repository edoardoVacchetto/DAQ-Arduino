import serial
import time
import struct
from datetime import datetime
import matplotlib.pyplot as plt
import matplotlib.animation as animation
from collections import deque
import numpy as np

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

class RealTimePlot:
    def __init__(self, max_points=1000):
        self.max_points = max_points
        self.fig, self.ax = plt.subplots(figsize=(12, 8))
        self.lines = {}
        self.data = {}
        self.colors = ['blue', 'red', 'green', 'orange', 'purple', 'brown', 'pink', 'gray']
        
        # Set up the plot
        self.ax.set_xlabel('Time (seconds)')
        self.ax.set_ylabel('ADC Value')
        self.ax.set_title('SCAMPI DAQ - Real-time Data Acquisition')
        self.ax.grid(True, alpha=0.3)
        self.ax.set_ylim(0, 1024)  # ADC range
        
        self.start_time = time.time()
        
    def init_plot(self):
        """Initialize empty plot lines for each channel - only first 4 channels in legend"""
        for i in range(8):  # Support up to 8 channels but only show 4 in legend
            self.data[i] = deque(maxlen=self.max_points)
            self.lines[i], = self.ax.plot([], [], 
                                         label=f'Channel {i}' if i < 4 else f'_nolegend_',  # Hide channels >3 from legend
                                         color=self.colors[i % len(self.colors)],
                                         linewidth=1.5,
                                         alpha=0.8)
        
        # Create legend with only first 4 channels
        self.ax.legend(loc='upper right', fontsize=10)
        return list(self.lines.values())
    
    def update_plot(self, frame_data):
        """Update plot with new data"""
        if not frame_data:
            return list(self.lines.values())
        
        channel_id, value, seconds, microseconds = frame_data
        current_time = seconds + microseconds / 1e6
        
        # Add data to the appropriate channel
        if channel_id in self.data:
            self.data[channel_id].append((current_time, value))
        
        # Update all lines
        for ch_id, line in self.lines.items():
            if self.data[ch_id]:
                times, values = zip(*self.data[ch_id])
                line.set_data(times, values)
        
        # Auto-scale x-axis to show recent data
        if any(self.data.values()):
            all_times = []
            for ch_data in self.data.values():
                if ch_data:
                    times, _ = zip(*ch_data)
                    all_times.extend(times)
            
            if all_times:
                current_max = max(all_times)
                self.ax.set_xlim(current_max - 10, current_max + 1)  # Show last 10 seconds
        
        return list(self.lines.values())

def read_serial_data_binary(port, baudrate=2000000, filename=None, enable_plot=True, save_to_file=True):
    """
    Read binary data from serial port with optional file saving and real-time plotting
    """
    if save_to_file and filename is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"binary_data_{timestamp}.bin"
    
    # Text file for human-readable output
    text_filename = filename.replace('.bin', '.txt') if save_to_file else None
    
    # Initialize real-time plot
    rt_plot = None
    if enable_plot:
        rt_plot = RealTimePlot(max_points=2000)
        print("Initializing real-time plot...")
    
    try:
        ser = serial.Serial(port, baudrate, timeout=1)
        print(f"Connected to {port} at {baudrate} baud")
        
        if save_to_file:
            print(f"Binary data: {filename}")
            print(f"Text data: {text_filename}")
        else:
            print("File saving: DISABLED")
            
        print("Press Ctrl+C to stop...")
        if enable_plot:
            print("Real-time plotting enabled - close plot window to stop acquisition")
            print("Legend shows: Channel 0, Channel 1, Channel 2, Channel 3")
        print()
        
        frame_count = 0
        start_time = time.time()
        last_update_time = start_time
        
        # For animation
        latest_frame = None
        
        def update_animation(frame):
            """Animation update function"""
            if latest_frame:
                return rt_plot.update_plot(latest_frame)
            return list(rt_plot.lines.values())
        
        # Start animation if plotting is enabled
        anim = None
        if enable_plot:
            anim = animation.FuncAnimation(
                rt_plot.fig, update_animation, init_func=rt_plot.init_plot,
                interval=50, blit=True, cache_frame_data=False
            )
            plt.ion()  # Interactive mode
            plt.show(block=False)
        
        # Open files only if saving is enabled
        bin_file = open(filename, 'wb') if save_to_file else None
        txt_file = open(text_filename, 'w') if save_to_file else None
        
        try:
            buffer = bytearray()
            
            while True:
                # Check if plot window is still open
                if enable_plot and not plt.fignum_exists(rt_plot.fig.number):
                    print("\nPlot window closed - stopping acquisition")
                    break
                
                # Read available data
                if ser.in_waiting > 0:
                    data = ser.read(ser.in_waiting)
                    buffer.extend(data)
                
                # Process complete frames (12 bytes each)
                frames_processed = 0
                while len(buffer) >= 12:
                    # Find frame start marker (0xAA)
                    start_idx = -1
                    for i in range(min(len(buffer), 100)):
                        if buffer[i] == 0xAA:
                            start_idx = i
                            break
                    
                    if start_idx == -1:
                        if len(buffer) > 10:
                            buffer = buffer[-10:]
                        else:
                            buffer.clear()
                        break
                    
                    if start_idx > 0:
                        buffer = buffer[start_idx:]
                    
                    if len(buffer) < 12:
                        break
                    
                    # Extract and parse frame
                    frame = bytes(buffer[:12])
                    del buffer[:12]
                    
                    channel_id, value, seconds, microseconds = parse_binary_frame(frame)
                    
                    # Store latest frame for animation
                    latest_frame = (channel_id, value, seconds, microseconds)
                    
                    # Write to files only if saving is enabled
                    if save_to_file:
                        bin_file.write(frame)
                        bin_file.flush()
                        
                        timestamp_str = f"{seconds}.{microseconds:06d}"
                        txt_file.write(f"{channel_id}:{value},{timestamp_str}\n")
                        txt_file.flush()
                    
                    frame_count += 1
                    frames_processed += 1
                
                # Update progress display
                current_time = time.time()
                if current_time - last_update_time >= 0.1 or frames_processed > 0:
                    elapsed = current_time - start_time
                    if elapsed > 0:
                        fps = frame_count / elapsed
                        file_status = " | File: SAVING" if save_to_file else " | File: NOT SAVING"
                        progress_line = f"Frames: {frame_count} | Time: {elapsed:.1f}s | Rate: {fps:.1f} fps | Buffer: {len(buffer)} bytes{file_status}"
                        print(f"\r{progress_line}", end="", flush=True)
                    last_update_time = current_time
                
                # Process GUI events for the plot
                if enable_plot:
                    plt.pause(0.001)
                else:
                    time.sleep(0.001)
                        
        except KeyboardInterrupt:
            print("\n\nStopped by user")
            
        finally:
            # Close files if they were opened
            if bin_file:
                bin_file.close()
            if txt_file:
                txt_file.close()
                
    except serial.SerialException as e:
        print(f"\nSerial error: {e}")
    except Exception as e:
        print(f"\nUnexpected error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        if 'ser' in locals() and ser.is_open:
            ser.close()
        
        # Clean up plot
        if enable_plot and anim:
            anim.event_source.stop()
            plt.ioff()
            plt.close()
        
        # Final update
        elapsed = time.time() - start_time
        if elapsed > 0 and frame_count > 0:
            file_status = " | Data saved to files" if save_to_file else " | Data not saved"
            final_line = f"\rCompleted! Frames: {frame_count} | Time: {elapsed:.1f}s | Rate: {frame_count/elapsed:.1f} fps{file_status}"
            print(final_line)
        else:
            print(f"\rCompleted! Frames: {frame_count}")

def parse_binary_frame(frame_data):
    """
    Parse binary frame: [0xAA][1B ID][2B Value][4B Seconds][4B Microseconds]
    Total: 12 bytes (indexes 0-11)
    """
    if len(frame_data) != 12:
        raise ValueError(f"Frame length error: expected 12 bytes, got {len(frame_data)}")
    
    if frame_data[0] != 0xAA:
        raise ValueError("Invalid frame marker")
    
    try:
        channel_id = frame_data[1]
        value = (frame_data[2] << 8) | frame_data[3]
        seconds = (frame_data[4] << 24) | (frame_data[5] << 16) | (frame_data[6] << 8) | frame_data[7]
        microseconds = (frame_data[8] << 24) | (frame_data[9] << 16) | (frame_data[10] << 8) | frame_data[11]
        
        return channel_id, value, seconds, microseconds
        
    except IndexError as e:
        raise ValueError(f"Frame parsing index error: {e}")

def list_serial_ports():
    """List available serial ports"""
    import serial.tools.list_ports
    ports = serial.tools.list_ports.comports()
    for port, desc, hwid in sorted(ports):
        print(f"  {port}: {desc}")

def get_user_choice(prompt, default='y'):
    """Get yes/no input from user with default value"""
    choice = input(prompt).strip().lower()
    if choice == '':
        return default == 'y'
    return choice in ['y', 'yes', '1']

if __name__ == "__main__":
    print_shrimp_art()
    print("Available serial ports:")
    list_serial_ports()
    print()
    
    port = input("Enter COM port (e.g., COM3): ").strip()
    
    # Ask user for preferences
    enable_plot = get_user_choice("Enable real-time plotting? (Y/n): ", 'y')
    save_to_file = get_user_choice("Save data to files? (Y/n): ", 'y')
    
    # Display configuration summary
    print("\nConfiguration Summary:")
    print(f"  - COM Port: {port}")
    print(f"  - Real-time Plotting: {'ENABLED' if enable_plot else 'DISABLED'}")
    print(f"  - File Saving: {'ENABLED' if save_to_file else 'DISABLED'}")
    
    if enable_plot:
        print("  - Close plot window to stop acquisition")
    else:
        print("  - Press Ctrl+C to stop acquisition")
    
    print("\nStarting acquisition...")
    read_serial_data_binary(port, enable_plot=enable_plot, save_to_file=save_to_file)