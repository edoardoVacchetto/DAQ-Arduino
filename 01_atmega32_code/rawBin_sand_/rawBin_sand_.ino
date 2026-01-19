// ===== CONFIGURATION SECTION =====
// Channel configuration: 1 = enable, 0 = disable
const bool CHANNEL_ENABLED[] = {1, 1, 1, 1, 1}; // CH0, CH1, CH2, CH3, CH4

// Sample rates for each channel (1-2000 Hz)
const unsigned long CHANNEL_RATES[] = {1000, 500, 2, 2, 2}; // CH0, CH1, CH2, CH3, CH4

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

void setup() {
  Serial.begin(2000000); // Increased baud rate for faster transmission
  
  // Optimize ADC for faster sampling
  ADCSRA = (ADCSRA & 0xf8) | 0x04; // Prescaler 16 (1MHz)
  
  // Configure digital input buffers
  byte didr0_mask = 0x00;
  for (int i = 0; i < NUM_CHANNELS; i++) {
    if (CHANNEL_ENABLED[i]) {
      didr0_mask |= (1 << i);
      channelIntervals[i] = (1000000 / CHANNEL_RATES[i]) / TIMER_INTERVAL_US;
    }
  }
  DIDR0 = didr0_mask;
  
  setupTimer();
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
  // Update 64-bit timestamp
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

void loop() {
  unsigned long currentTime = millis();
  
  // Sample channels
  for (int i = 0; i < NUM_CHANNELS; i++) {
    if (CHANNEL_ENABLED[i]) {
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
  
  // Small delay to prevent overwhelming the loop
  delayMicroseconds(50);
}