import serial
import time
import struct
from datetime import datetime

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

def read_serial_data_binary(port, baudrate=2000000, filename=None):
    """
    Read binary data from serial port and save to file
    """
    if filename is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"binary_data_{timestamp}.bin"
    
    # Text file for human-readable output
    text_filename = filename.replace('.bin', '.txt')
    
    try:
        ser = serial.Serial(port, baudrate, timeout=1)
        print(f"Connected to {port} at {baudrate} baud")
        print(f"Binary data: {filename}")
        print(f"Text data: {text_filename}")
        print("Press Ctrl+C to stop...")
        print()  # Empty line before the progress line
        
        frame_count = 0
        start_time = time.time()
        last_update_time = start_time
        
        with open(filename, 'wb') as bin_file, open(text_filename, 'w') as txt_file:
            buffer = bytearray()
            
            try:
                while True:
                    # Read available data
                    if ser.in_waiting > 0:
                        data = ser.read(ser.in_waiting)
                        buffer.extend(data)
                    
                    # Process complete frames (12 bytes each)
                    frames_processed = 0
                    while len(buffer) >= 12:
                        # Find frame start marker (0xAA)
                        start_idx = -1
                        for i in range(min(len(buffer), 100)):  # Search first 100 bytes
                            if buffer[i] == 0xAA:
                                start_idx = i
                                break
                        
                        if start_idx == -1:
                            # No marker found, keep last few bytes
                            if len(buffer) > 10:
                                buffer = buffer[-10:]
                            else:
                                buffer.clear()
                            break
                        
                        if start_idx > 0:
                            # Remove bytes before marker
                            buffer = buffer[start_idx:]
                        
                        if len(buffer) < 12:
                            break  # Incomplete frame
                        
                        # Extract and parse frame (12 bytes)
                        frame = bytes(buffer[:12])
                        del buffer[:12]  # Remove processed frame
                        
                        # Parse binary frame
                        channel_id, value, seconds, microseconds = parse_binary_frame(frame)
                        
                        # Write binary frame to file
                        bin_file.write(frame)
                        bin_file.flush()
                        
                        # Write text version to file
                        timestamp_str = f"{seconds}.{microseconds:06d}"
                        txt_file.write(f"{channel_id}:{value},{timestamp_str}\n")
                        txt_file.flush()
                        
                        frame_count += 1
                        frames_processed += 1
                    
                    # Update progress display (more frequent updates)
                    current_time = time.time()
                    if current_time - last_update_time >= 0.1 or frames_processed > 0:  # Update every 100ms or when frames are processed
                        elapsed = current_time - start_time
                        if elapsed > 0:
                            # Use carriage return to update the same line
                            fps = frame_count / elapsed
                            progress_line = f"Frames: {frame_count} | Time: {elapsed:.1f}s | Rate: {fps:.1f} fps | Buffer: {len(buffer)} bytes"
                            print(f"\r{progress_line}", end="", flush=True)
                        last_update_time = current_time
                    
                    # Small delay to prevent CPU overload
                    time.sleep(0.001)
                            
            except KeyboardInterrupt:
                print("\n\nStopped by user")
                
    except serial.SerialException as e:
        print(f"\nSerial error: {e}")
    except Exception as e:
        print(f"\nUnexpected error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        if 'ser' in locals() and ser.is_open:
            ser.close()
        
        # Final update on the same line
        elapsed = time.time() - start_time
        if elapsed > 0 and frame_count > 0:
            final_line = f"\rCompleted! Frames: {frame_count} | Time: {elapsed:.1f}s | Rate: {frame_count/elapsed:.1f} fps"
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
        # Unpack binary data (big endian)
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

if __name__ == "__main__":
    print_shrimp_art()
    print("Available serial ports:")
    list_serial_ports()
    print()
    port = input("Enter COM port (e.g., COM3): ").strip()
    print()
    read_serial_data_binary(port)