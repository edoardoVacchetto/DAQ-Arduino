// ===== CONFIGURATION SECTION =====
// Default channel configuration: 1 = enable, 0 = disable
bool CHANNEL_ENABLED[] = {1, 1, 1, 1, 1}; // CH0, CH1, CH2, CH3, CH4

// Default sample rates for each channel (1-2000 Hz)
unsigned long CHANNEL_RATES[] = {1000, 500, 2, 2, 2}; // CH0, CH1, CH2, CH3, CH4

// Pin assignments
const int CHANNEL_PINS[] = {A0, A1, A2, A3, A4};
const int NUM_CHANNELS = 5;

// ===== SERIAL OPTIMIZATION =====
#define SERIAL_BUFFER_SIZE 256
uint8_t serialBuffer[SERIAL_BUFFER_SIZE];
uint16_t bufferIndex = 0;
const unsigned long FLUSH_INTERVAL_MS = 10; // Flush buffer every 10ms
unsigned long lastFlushTime = 0;
const uint8_t FRAME_START_MARKER = 0xAA; // Frame delimiter

// ===== TIMER CONFIGURATION =====
const unsigned long TIMER_INTERVAL_US = 500; // 500us = 2kHz base rate
const unsigned long TIMER_TICKS_PER_US = 2; // 2MHz timer = 2 ticks per microsecond

// 64-bit timestamp to avoid overflow
volatile uint32_t globalTimestampHigh = 0; // High 32 bits (seconds)
volatile uint32_t globalTimestampLow = 0;  // Low 32 bits (microseconds)

// Channel sampling counters
unsigned long channelCounters[NUM_CHANNELS] = {0};
unsigned long channelIntervals[NUM_CHANNELS] = {0}; // In timer ticks

// ===== COMMAND PROCESSING =====
#define COMMAND_BUFFER_SIZE 64
char commandBuffer[COMMAND_BUFFER_SIZE];
uint8_t commandIndex = 0;
bool samplingEnabled = false; // Start with sampling disabled

void setup() {
  Serial.begin(2000000); // Increased baud rate for faster transmission
  
  // Optimize ADC for faster sampling
  ADCSRA = (ADCSRA & 0xf8) | 0x04; // Prescaler 16 (1MHz)
  
  // Initialize channel configuration
  updateChannelConfiguration();
  
  setupTimer();
  
  // Send ready message with clear identifier
  Serial.println("=== SCAMPI DAQ READY ===");
  Serial.println("Type 'START' to begin sampling");
  Serial.println("========================");
  sendStatus();
}

void updateChannelConfiguration() {
  // Configure digital input buffers based on enabled channels
  byte didr0_mask = 0x00;
  for (int i = 0; i < NUM_CHANNELS; i++) {
    if (CHANNEL_ENABLED[i]) {
      didr0_mask |= (1 << i);
      channelIntervals[i] = (1000000 / CHANNEL_RATES[i]) / TIMER_INTERVAL_US;
    } else {
      channelIntervals[i] = 0; // Disabled channel
    }
  }
  DIDR0 = didr0_mask;
}

void setupTimer() {
  noInterrupts();
  
  // Clear Timer1 configuration
  TCCR1A = 0;
  TCCR1B = 0;
  TCNT1 = 0;
  
  // Calculate compare match value
  unsigned long compareValue = (TIMER_INTERVAL_US * TIMER_TICKS_PER_US) - 1;
  OCR1A = compareValue;
  
  // CTC mode, prescaler 8
  TCCR1B |= (1 << WGM12);
  TCCR1B |= (1 << CS11);
  
  // Enable timer compare interrupt
  TIMSK1 |= (1 << OCIE1A);
  
  interrupts();
}

ISR(TIMER1_COMPA_vect) {
  // Update 64-bit timestamp (always running for consistent timing)
  globalTimestampLow += TIMER_INTERVAL_US;
  
  // Handle carry-over from low to high part
  if (globalTimestampLow >= 1000000) {
    globalTimestampHigh += globalTimestampLow / 1000000;
    globalTimestampLow %= 1000000;
  }
}

void getCurrentTimestamp(uint32_t &seconds, uint32_t &microseconds) {
  noInterrupts();
  seconds = globalTimestampHigh;
  microseconds = globalTimestampLow;
  
  // Add the current timer ticks for sub-interval precision
  unsigned int currentTicks = TCNT1;
  microseconds += (currentTicks / TIMER_TICKS_PER_US);
  
  // Handle potential carry-over after adding ticks
  if (microseconds >= 1000000) {
    seconds += microseconds / 1000000;
    microseconds %= 1000000;
  }
  interrupts();
}

void addBinaryFrame(int channelID, int value, uint32_t seconds, uint32_t microseconds) {
  // Check if we have space for a new frame (12 bytes)
  if (bufferIndex + 12 > SERIAL_BUFFER_SIZE) {
    flushSerialBuffer();
  }
  
  // Add frame to buffer (12 bytes total)
  serialBuffer[bufferIndex++] = FRAME_START_MARKER;  // Byte 0: Frame delimiter
  serialBuffer[bufferIndex++] = channelID;           // Byte 1: Channel ID
  
  // 2-byte value (big endian)
  serialBuffer[bufferIndex++] = (value >> 8) & 0xFF; // Byte 2: High byte
  serialBuffer[bufferIndex++] = value & 0xFF;        // Byte 3: Low byte
  
  // 4-byte seconds (big endian)
  serialBuffer[bufferIndex++] = (seconds >> 24) & 0xFF; // Byte 4
  serialBuffer[bufferIndex++] = (seconds >> 16) & 0xFF; // Byte 5
  serialBuffer[bufferIndex++] = (seconds >> 8) & 0xFF;  // Byte 6
  serialBuffer[bufferIndex++] = seconds & 0xFF;         // Byte 7
  
  // 4-byte microseconds (big endian)
  serialBuffer[bufferIndex++] = (microseconds >> 24) & 0xFF; // Byte 8
  serialBuffer[bufferIndex++] = (microseconds >> 16) & 0xFF; // Byte 9
  serialBuffer[bufferIndex++] = (microseconds >> 8) & 0xFF;  // Byte 10
  serialBuffer[bufferIndex++] = microseconds & 0xFF;         // Byte 11
}

void flushSerialBuffer() {
  if (bufferIndex > 0) {
    Serial.write(serialBuffer, bufferIndex);
    bufferIndex = 0;
  }
}

void processCommand() {
  if (commandIndex == 0) return;
  
  commandBuffer[commandIndex] = '\0'; // Null terminate
  String command = String(commandBuffer);
  command.trim();
  command.toUpperCase(); // Convert to uppercase for case-insensitive matching
  
  // Reset command buffer
  commandIndex = 0;
  
  // Process command
  if (command == "START") {
    samplingEnabled = true;
    // Clear any pending data in buffer
    bufferIndex = 0;
    Serial.println("CMD_ACK START");
    Serial.println("Sampling started successfully");
  }
  else if (command == "STOP") {
    samplingEnabled = false;
    // Flush any remaining data before stopping
    flushSerialBuffer();
    Serial.println("CMD_ACK STOP");
    Serial.println("Sampling stopped");
  }
  else if (command == "STATUS") {
    sendStatus();
  }
  else if (command == "RESET") {
    resetSystem();
  }
  else if (command.startsWith("RATE")) {
    // Format: RATE channel,rate (e.g., RATE 0,1000)
    int channel = -1;
    unsigned long rate = 0;
    
    if (sscanf(command.c_str(), "RATE %d,%lu", &channel, &rate) == 2) {
      if (channel >= 0 && channel < NUM_CHANNELS && rate >= 1 && rate <= 2000) {
        CHANNEL_RATES[channel] = rate;
        updateChannelConfiguration();
        Serial.print("CMD_ACK RATE CH");
        Serial.print(channel);
        Serial.print("=");
        Serial.println(rate);
        Serial.println("Rate change applied successfully");
      } else {
        Serial.println("CMD_ERR Invalid channel or rate");
        Serial.println("Usage: RATE channel,rate (e.g., RATE 0,1000)");
        Serial.println("Channel: 0-4, Rate: 1-2000 Hz");
      }
    } else {
      Serial.println("CMD_ERR Invalid RATE format");
      Serial.println("Usage: RATE channel,rate (e.g., RATE 0,1000)");
    }
  }
  else if (command.startsWith("CHANNEL")) {
    // Format: CHANNEL channel,state (e.g., CHANNEL 0,1)
    int channel = -1;
    int state = -1;
    
    if (sscanf(command.c_str(), "CHANNEL %d,%d", &channel, &state) == 2) {
      if (channel >= 0 && channel < NUM_CHANNELS && (state == 0 || state == 1)) {
        CHANNEL_ENABLED[channel] = state;
        updateChannelConfiguration();
        Serial.print("CMD_ACK CHANNEL CH");
        Serial.print(channel);
        Serial.print("=");
        Serial.println(state ? "ENABLED" : "DISABLED");
      } else {
        Serial.println("CMD_ERR Invalid channel or state");
        Serial.println("Usage: CHANNEL channel,state (e.g., CHANNEL 2,0)");
        Serial.println("Channel: 0-4, State: 0=disabled, 1=enabled");
      }
    } else {
      Serial.println("CMD_ERR Invalid CHANNEL format");
      Serial.println("Usage: CHANNEL channel,state (e.g., CHANNEL 2,0)");
    }
  }
  else if (command == "HELP") {
    showHelp();
  }
  else {
    Serial.println("CMD_ERR Unknown command");
    Serial.println("Type 'HELP' for available commands");
  }
}

void showHelp() {
  Serial.println("=== AVAILABLE COMMANDS ===");
  Serial.println("START     - Start data acquisition");
  Serial.println("STOP      - Stop data acquisition");
  Serial.println("STATUS    - Get system status");
  Serial.println("RESET     - Reset timestamp and counters");
  Serial.println("RATE      - Set sample rate (RATE 0,1000)");
  Serial.println("CHANNEL   - Enable/disable channel (CHANNEL 2,0)");
  Serial.println("HELP      - Show this help message");
  Serial.println("==========================");
}

void sendStatus() {
  Serial.println("=== DAQ STATUS ===");
  Serial.print("Sampling: ");
  Serial.println(samplingEnabled ? "ENABLED" : "DISABLED");
  Serial.print("Timestamp: ");
  Serial.print(globalTimestampHigh);
  Serial.print(".");
  Serial.println(globalTimestampLow);
  
  Serial.println("Channels:");
  for (int i = 0; i < NUM_CHANNELS; i++) {
    Serial.print("  CH");
    Serial.print(i);
    Serial.print(": ");
    Serial.print(CHANNEL_ENABLED[i] ? "ENABLED" : "DISABLED");
    Serial.print(" @ ");
    Serial.print(CHANNEL_RATES[i]);
    Serial.println(" Hz");
  }
  Serial.println("==================");
}

void resetSystem() {
  // Reset timestamp
  globalTimestampHigh = 0;
  globalTimestampLow = 0;
  
  // Reset channel counters
  for (int i = 0; i < NUM_CHANNELS; i++) {
    channelCounters[i] = 0;
  }
  
  // Clear serial buffer
  bufferIndex = 0;
  
  Serial.println("CMD_ACK RESET");
  Serial.println("System reset complete");
}

void checkForCommands() {
  while (Serial.available() > 0) {
    char c = Serial.read();
    
    // Ignore carriage returns, only process newlines and printable characters
    if (c == '\r') {
      continue;
    }
    
    if (c == '\n') {
      if (commandIndex > 0) { // Only process non-empty commands
        processCommand();
      }
    } else if (commandIndex < COMMAND_BUFFER_SIZE - 1 && isPrintable(c)) {
      commandBuffer[commandIndex++] = c;
    } else if (commandIndex >= COMMAND_BUFFER_SIZE - 1) {
      // Buffer overflow
      commandIndex = 0;
      Serial.println("CMD_ERR Command too long");
    }
  }
}

void loop() {
  // Always check for commands first (highest priority)
  checkForCommands();
  
  // Only sample if enabled
  if (samplingEnabled) {
    unsigned long currentTime = millis();
    
    // Sample channels
    for (int i = 0; i < NUM_CHANNELS; i++) {
      if (CHANNEL_ENABLED[i] && channelIntervals[i] > 0) {
        channelCounters[i]++;
        
        if (channelCounters[i] >= channelIntervals[i]) {
          channelCounters[i] = 0;
          
          // Get timestamp and sample
          uint32_t seconds, microseconds;
          getCurrentTimestamp(seconds, microseconds);
          int value = analogRead(CHANNEL_PINS[i]);
          
          // Add to serial buffer
          addBinaryFrame(i, value, seconds, microseconds);
        }
      }
    }
    
    // Periodic flush to avoid buffer overflows
    if (currentTime - lastFlushTime >= FLUSH_INTERVAL_MS) {
      flushSerialBuffer();
      lastFlushTime = currentTime;
    }
  } else {
    // When not sampling, be more responsive to commands
    delayMicroseconds(100);
  }
}