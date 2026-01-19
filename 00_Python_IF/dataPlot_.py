import csv
import matplotlib.pyplot as plt
import os
import glob
import sys

def simple_plot(csv_file_path):
    """
    Simple plot of SCAMPI DAQ CSV data with separate windows for each channel
    """
    try:
        # Check if file exists and is readable
        if not os.path.exists(csv_file_path):
            raise FileNotFoundError(f"File '{csv_file_path}' does not exist")
        
        if not os.access(csv_file_path, os.R_OK):
            raise PermissionError(f"No read permission for file '{csv_file_path}'")
        
        # Read data
        channels_data = {}
        line_count = 0
        error_count = 0
        
        with open(csv_file_path, 'r') as file:
            reader = csv.DictReader(file)
            
            # Check if required columns exist
            if not reader.fieldnames:
                raise ValueError("CSV file appears to be empty or invalid")
            
            required_columns = ['channel-number', 'timestamp', 'value']
            for col in required_columns:
                if col not in reader.fieldnames:
                    raise ValueError(f"Required column '{col}' not found in CSV file")
            
            for row in reader:
                line_count += 1
                try:
                    channel = int(row['channel-number'])
                    timestamp = float(row['timestamp'])
                    value = float(row['value'])
                    
                    if channel not in channels_data:
                        channels_data[channel] = {'time': [], 'value': []}
                    
                    channels_data[channel]['time'].append(timestamp)
                    channels_data[channel]['value'].append(value)
                    
                except (ValueError, KeyError) as e:
                    error_count += 1
                    if error_count <= 5:  # Only show first 5 errors to avoid spam
                        print(f"Warning: Skipping invalid row {line_count} - {e}")
                    continue
        
        if error_count > 5:
            print(f"... and {error_count - 5} more errors")
        
        if not channels_data:
            print("Error: No valid data found in the file after processing.")
            return
        
        print(f"Successfully processed {line_count - error_count} valid data points from {len(channels_data)} channels")
        
        # Convert to relative time
        channels = sorted(channels_data.keys())
        
        # Create separate figure for each channel
        figures = []
        for channel in channels:
            data = channels_data[channel]
            min_time = min(data['time'])
            rel_time = [t - min_time for t in data['time']]
            
            # Create new figure for this channel
            fig = plt.figure(figsize=(10, 5))
            fig.canvas.manager.set_window_title(f'Channel {channel} - {os.path.basename(csv_file_path)}')
            
            plt.plot(rel_time, data['value'], 'b.-', markersize=1, linewidth=0.5)
            plt.title(f'Channel {channel} - {os.path.basename(csv_file_path)}', fontsize=14, fontweight='bold')
            plt.ylabel('Value')
            plt.xlabel('Time (seconds)')
            plt.grid(True, alpha=0.3)
            
            # Add some statistics to the plot
            mean_val = sum(data['value']) / len(data['value'])
            min_val = min(data['value'])
            max_val = max(data['value'])
            stats_text = f'Min: {min_val:.2f}\nMax: {max_val:.2f}\nMean: {mean_val:.2f}\nPoints: {len(data["value"])}'
            plt.annotate(stats_text, xy=(0.02, 0.98), xycoords='axes fraction', 
                        bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="gray", alpha=0.8),
                        verticalalignment='top', fontsize=9)
            
            figures.append(fig)
        
        # Show all figures
        print(f"Opened {len(figures)} separate windows for each channel.")
        print("Close each window individually or use plt.close('all') in Python console to close all.")
        plt.show()
        
    except FileNotFoundError as e:
        print(f"❌ File Error: {e}")
    except PermissionError as e:
        print(f"❌ Permission Error: {e}")
    except ValueError as e:
        print(f"❌ Data Error: {e}")
    except csv.Error as e:
        print(f"❌ CSV Parsing Error: {e}")
    except Exception as e:
        print(f"❌ Unexpected Error: {e}")
        import traceback
        traceback.print_exc()

def simple_plot_alternative(csv_file_path):
    """
    Alternative version: Separate windows but with interactive navigation
    """
    try:
        # Check if file exists and is readable
        if not os.path.exists(csv_file_path):
            raise FileNotFoundError(f"File '{csv_file_path}' does not exist")
        
        # Read data
        channels_data = {}
        
        with open(csv_file_path, 'r') as file:
            reader = csv.DictReader(file)
            
            for row in reader:
                try:
                    channel = int(row['channel-number'])
                    timestamp = float(row['timestamp'])
                    value = float(row['value'])
                    
                    if channel not in channels_data:
                        channels_data[channel] = {'time': [], 'value': []}
                    
                    channels_data[channel]['time'].append(timestamp)
                    channels_data[channel]['value'].append(value)
                    
                except (ValueError, KeyError):
                    continue
        
        if not channels_data:
            print("No valid data found.")
            return
        
        channels = sorted(channels_data.keys())
        
        # Use plt.subplots but show separately
        for i, channel in enumerate(channels):
            data = channels_data[channel]
            min_time = min(data['time'])
            rel_time = [t - min_time for t in data['time']]
            
            # Create new figure
            plt.figure(i+1)  # Use different figure numbers
            plt.plot(rel_time, data['value'], 'b-', linewidth=1)
            plt.title(f'Channel {channel} - {os.path.basename(csv_file_path)}')
            plt.ylabel('Value')
            plt.xlabel('Time (seconds)')
            plt.grid(True, alpha=0.3)
        
        plt.show()
        
    except Exception as e:
        print(f"Error: {e}")

def find_scampi_files():
    """
    Find all SCAMPI CSV files (both raw and converted)
    """
    # Look for both raw and converted files
    raw_files = glob.glob("scampi_raw_*.csv")
    converted_files = glob.glob("scampi_converted_*.csv")
    
    # Combine and sort by modification time (newest first)
    all_files = raw_files + converted_files
    all_files.sort(key=os.path.getmtime, reverse=True)
    
    return all_files

def display_file_list(files):
    """
    Display the list of available files with numbers and details
    """
    if not files:
        print("No SCAMPI CSV files found in current directory.")
        return
    
    print("\nAvailable SCAMPI CSV files:")
    print("=" * 60)
    for i, file in enumerate(files, 1):
        try:
            file_size = os.path.getsize(file)
            file_type = "RAW" if "raw" in file.lower() else "CONVERTED"
            
            # Try to get some basic info about the file
            line_count = 0
            with open(file, 'r') as f:
                line_count = sum(1 for line in f)
            
            channels = set()
            if line_count > 1:  # Has at least header + one data row
                with open(file, 'r') as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        try:
                            channels.add(int(row['channel-number']))
                        except:
                            pass
            
            channels_info = f", {len(channels)} channels" if channels else ""
            data_points = line_count - 1  # Subtract header
            
            print(f"{i:2d}. {file}")
            print(f"     Type: {file_type}, Size: {file_size:>6} bytes, Data: {data_points} points{channels_info}")
            
        except Exception as e:
            print(f"{i:2d}. {file} (Error reading file info: {e})")
    
    print("=" * 60)

def get_file_choice(files):
    """
    Get user choice for which file to plot
    """
    while True:
        try:
            choice = input(f"\nSelect file to plot (1-{len(files)}) or 'q' to quit: ").strip()
            
            if choice.lower() == 'q':
                return None
            
            choice_num = int(choice)
            if 1 <= choice_num <= len(files):
                return files[choice_num - 1]
            else:
                print(f"❌ Please enter a number between 1 and {len(files)}")
                
        except ValueError:
            print("❌ Please enter a valid number")
        except KeyboardInterrupt:
            print("\nOperation cancelled by user.")
            return None

def manual_file_input():
    """
    Allow manual file input if no automatic files are found
    """
    while True:
        try:
            filename = input("\nEnter the CSV filename (or 'q' to quit): ").strip()
            
            if filename.lower() == 'q':
                return None
            
            if not filename:
                print("❌ Please enter a filename.")
                continue
                
            # Add .csv extension if not present
            if not filename.lower().endswith('.csv'):
                filename += '.csv'
            
            if os.path.exists(filename):
                return filename
            else:
                print(f"❌ Error: File '{filename}' not found. Please try again.")
                
        except KeyboardInterrupt:
            print("\nOperation cancelled by user.")
            return None

def get_plot_style():
    """
    Ask user if they want separate windows or single window with subplots
    """
    while True:
        try:
            print("\nChoose plot style:")
            print("1. Separate window for each channel")
            print("2. Single window with subplots (traditional)")
            choice = input("Enter choice (1 or 2): ").strip()
            
            if choice == '1':
                return 'separate'
            elif choice == '2':
                return 'single'
            else:
                print("❌ Please enter 1 or 2")
                
        except KeyboardInterrupt:
            print("\nOperation cancelled by user.")
            return 'separate'  # Default to separate

def simple_plot_single_window(csv_file_path):
    """
    Original version: Single window with subplots
    """
    try:
        # Read data
        channels_data = {}
        
        with open(csv_file_path, 'r') as file:
            reader = csv.DictReader(file)
            for row in reader:
                try:
                    channel = int(row['channel-number'])
                    timestamp = float(row['timestamp'])
                    value = float(row['value'])
                    
                    if channel not in channels_data:
                        channels_data[channel] = {'time': [], 'value': []}
                    
                    channels_data[channel]['time'].append(timestamp)
                    channels_data[channel]['value'].append(value)
                except (ValueError, KeyError):
                    continue
        
        if not channels_data:
            print("No valid data found.")
            return
        
        # Convert to relative time and plot
        channels = sorted(channels_data.keys())
        n_channels = len(channels)
        
        fig, axes = plt.subplots(n_channels, 1, figsize=(12, 3 * n_channels))
        if n_channels == 1:
            axes = [axes]
        
        for i, channel in enumerate(channels):
            data = channels_data[channel]
            min_time = min(data['time'])
            rel_time = [t - min_time for t in data['time']]
            
            axes[i].plot(rel_time, data['value'], 'b.-', markersize=1, linewidth=0.5)
            axes[i].set_title(f'Channel {channel}')
            axes[i].set_ylabel('Value')
            axes[i].grid(True, alpha=0.3)
            
            if i == len(channels) - 1:
                axes[i].set_xlabel('Time (seconds)')
        
        plt.tight_layout()
        plt.show()
        
    except Exception as e:
        print(f"Error plotting data: {e}")

if __name__ == "__main__":
    print("SCAMPI DAQ Data Plotter")
    print("=" * 50)
    
    try:
        # Find all SCAMPI CSV files
        csv_files = find_scampi_files()
        
        if not csv_files:
            # No automatic files found, ask for manual input
            print("No SCAMPI CSV files found in current directory.")
            csv_file = manual_file_input()
        else:
            # Display available files and let user choose
            display_file_list(csv_files)
            csv_file = get_file_choice(csv_files)
        
        # Plot the selected file
        if csv_file:
            # Ask user for plot style
            plot_style = get_plot_style()
            
            print(f"\n📊 Plotting data from: {csv_file}")
            
            if plot_style == 'separate':
                print("Opening separate window for each channel...")
                simple_plot(csv_file)
            else:
                print("Opening single window with subplots...")
                simple_plot_single_window(csv_file)
        else:
            print("No file selected. Exiting.")
            
    except KeyboardInterrupt:
        print("\n\nProgram interrupted by user. Exiting.")
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")