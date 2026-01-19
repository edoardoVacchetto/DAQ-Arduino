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
const uint8_t DATA_FRAME_START = 0xAA; // Data frame delimiter
const uint8_t CMD_FRAME_START = 0x7E;  // Command frame start
const uint8_t CMD_FRAME_END = 0x55;    // Command frame end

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
uint8_t commandBuffer[COMMAND_BUFFER_SIZE];
uint8_t commandIndex = 0;
bool commandInProgress = false;
bool samplingEnabled = false; // Start with sampling disabled

// Command definitions
enum CommandType {
  CMD_START = 0x01,
  CMD_STOP = 0x02,
  CMD_SET_RATE = 0x03,
  CMD_SET_CHANNEL = 0x04,
  CMD_GET_STATUS = 0x05,
  CMD_RESET = 0x06,
  CMD_HELP = 0x07
};

// Response codes
enum ResponseCode {
  RESP_ACK = 0x01,
  RESP_ERR = 0x02,
  RESP_STATUS = 0x03,
  RESP_HELP = 0x04
};

void setup() {
  Serial.begin(2000000); // Increased baud rate for faster transmission
  
  // Optimize ADC for faster sampling
  ADCSRA = (ADCSRA & 0xf8) | 0x04; // Prescaler 16 (1MHz)
  
  // Initialize channel configuration
  updateChannelConfiguration();
  
  setupTimer();
  
  // Send ready message using command response format
  sendCommandResponse(CMD_HELP, RESP_ACK, "SCAMPI DAQ READY - Send commands in binary format");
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
  serialBuffer[bufferIndex++] = DATA_FRAME_START;    // Byte 0: Frame delimiter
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

void sendCommandResponse(uint8_t command, uint8_t responseCode, const char* message) {
  // Calculate message length
  uint8_t msgLen = strlen(message);
  
  // Check if we have space in buffer (5 bytes header + message length)
  if (bufferIndex + 5 + msgLen > SERIAL_BUFFER_SIZE) {
    flushSerialBuffer();
  }
  
  // Add command response frame to buffer
  serialBuffer[bufferIndex++] = CMD_FRAME_START;     // Byte 0: Command frame start
  serialBuffer[bufferIndex++] = command;             // Byte 1: Original command
  serialBuffer[bufferIndex++] = responseCode;        // Byte 2: Response code
  serialBuffer[bufferIndex++] = msgLen;              // Byte 3: Message length
  
  // Add message bytes
  for (uint8_t i = 0; i < msgLen; i++) {
    serialBuffer[bufferIndex++] = message[i];
  }
  
  serialBuffer[bufferIndex++] = CMD_FRAME_END;       // Final byte: Command frame end
  flushSerialBuffer();
}

void sendStatusResponse() {
  // Create status message
  char statusMsg[200];
  char temp[50];
  
  strcpy(statusMsg, "Sampling: ");
  strcat(statusMsg, samplingEnabled ? "ENABLED" : "DISABLED");
  
  strcat(statusMsg, " | Timestamp: ");
  sprintf(temp, "%lu.%06lu", globalTimestampHigh, globalTimestampLow);
  strcat(statusMsg, temp);
  
  strcat(statusMsg, " | Channels: ");
  for (int i = 0; i < NUM_CHANNELS; i++) {
    if (i > 0) strcat(statusMsg, ", ");
    sprintf(temp, "CH%d:%s@%luHz", i, CHANNEL_ENABLED[i] ? "ON" : "OFF", CHANNEL_RATES[i]);
    strcat(statusMsg, temp);
  }
  
  sendCommandResponse(CMD_GET_STATUS, RESP_STATUS, statusMsg);
}

void sendHelpResponse() {
  const char* helpMsg = "Commands: START(0x01), STOP(0x02), RATE(0x03), CHANNEL(0x04), STATUS(0x05), RESET(0x06), HELP(0x07)";
  sendCommandResponse(CMD_HELP, RESP_HELP, helpMsg);
}

void flushSerialBuffer() {
  if (bufferIndex > 0) {
    Serial.write(serialBuffer, bufferIndex);
    bufferIndex = 0;
  }
}

void processBinaryCommand() {
  if (commandIndex < 4) return; // Minimum command frame size
  
  // Extract command components
  uint8_t commandType = commandBuffer[1];
  uint8_t param1 = commandBuffer[2];
  uint8_t param2 = commandBuffer[3];
  
  // Process command
  switch (commandType) {
    case CMD_START:
      samplingEnabled = true;
      bufferIndex = 0; // Clear any pending data
      sendCommandResponse(CMD_START, RESP_ACK, "Sampling started successfully");
      break;
      
    case CMD_STOP:
      samplingEnabled = false;
      flushSerialBuffer(); // Flush any remaining data
      sendCommandResponse(CMD_STOP, RESP_ACK, "Sampling stopped");
      break;
      
    case CMD_SET_RATE:
      if (param1 < NUM_CHANNELS && param2 >= 1 && param2 <= 200) {
        // Note: param2 is in 10Hz units to fit in 1 byte (1-200 = 10-2000Hz)
        CHANNEL_RATES[param1] = param2 * 10;
        updateChannelConfiguration();
        char msg[30];
        sprintf(msg, "CH%d rate set to %luHz", param1, CHANNEL_RATES[param1]);
        sendCommandResponse(CMD_SET_RATE, RESP_ACK, msg);
      } else {
        sendCommandResponse(CMD_SET_RATE, RESP_ERR, "Invalid channel or rate");
      }
      break;
      
    case CMD_SET_CHANNEL:
      if (param1 < NUM_CHANNELS && (param2 == 0 || param2 == 1)) {
        CHANNEL_ENABLED[param1] = param2;
        updateChannelConfiguration();
        char msg[30];
        sprintf(msg, "CH%d %s", param1, param2 ? "ENABLED" : "DISABLED");
        sendCommandResponse(CMD_SET_CHANNEL, RESP_ACK, msg);
      } else {
        sendCommandResponse(CMD_SET_CHANNEL, RESP_ERR, "Invalid channel or state");
      }
      break;
      
    case CMD_GET_STATUS:
      sendStatusResponse();
      break;
      
    case CMD_RESET:
      globalTimestampHigh = 0;
      globalTimestampLow = 0;
      for (int i = 0; i < NUM_CHANNELS; i++) {
        channelCounters[i] = 0;
      }
      bufferIndex = 0;
      sendCommandResponse(CMD_RESET, RESP_ACK, "System reset complete");
      break;
      
    case CMD_HELP:
      sendHelpResponse();
      break;
      
    default:
      sendCommandResponse(commandType, RESP_ERR, "Unknown command");
      break;
  }
}

void checkForCommands() {
  while (Serial.available() > 0) {
    uint8_t c = Serial.read();
    
    if (!commandInProgress) {
      // Looking for command frame start
      if (c == CMD_FRAME_START) {
        commandInProgress = true;
        commandIndex = 0;
        commandBuffer[commandIndex++] = c;
      }
    } else {
      // Already in command frame
      commandBuffer[commandIndex++] = c;
      
      // Check for command frame end or buffer overflow
      if (c == CMD_FRAME_END) {
        // Complete command received
        processBinaryCommand();
        commandInProgress = false;
        commandIndex = 0;
      } else if (commandIndex >= COMMAND_BUFFER_SIZE) {
        // Buffer overflow
        sendCommandResponse(0xFF, RESP_ERR, "Command too long");
        commandInProgress = false;
        commandIndex = 0;
      }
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