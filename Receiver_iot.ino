/*
 * Secure IoT Receiver - ESP8266 with OLED (SH1106)
 * Subscribes to MQTT, decrypts data, displays on OLED
 * Uses XOR encryption
 * 
 * OLED Connections:
 * SCL -> D2 (GPIO4)
 * SDA -> D1 (GPIO5)
 * VCC -> 3.3V
 * GND -> GND
 */

 #include <ESP8266WiFi.h>
 #include <PubSubClient.h>
 #include <Wire.h>
 #include <U8g2lib.h>
 
 // WiFi Credentials
 const char* ssid = "Fox";
 const char* password = "12345678";
 
 // MQTT Broker
 const char* mqtt_server = "broker.hivemq.com";
 const int mqtt_port = 1883;
 const char* mqtt_topic = "secure/iot/sensor";
 
 // Encryption Key - MUST match sender
 const char* encryptionKey = "MySecretKey12345";
 
 // OLED Initialization for SH1106 (SCL=GPIO4, SDA=GPIO5)
 // GPIO5 = D1 (SDA), GPIO4 = D2 (SCL)
 U8G2_SH1106_128X64_NONAME_F_HW_I2C u8g2(U8G2_R0, /* reset=*/U8X8_PIN_NONE, /* clock=*/4, /* data=*/5);
 
 // WiFi and MQTT clients
 WiFiClient espClient;
 PubSubClient client(espClient);
 
 // Last received data timestamp
 unsigned long lastReceived = 0;
 bool dataReceived = false;
 int msgCount = 0;
 
 // Current sensor values
 float currentTemp = 0.0;
 float currentHumidity = 0.0;
 String statusMsg = "Initializing...";
 
 void setup() {
   Serial.begin(115200);
   delay(100);
   
   Serial.println("\n\n=== RECEIVER WITH OLED ===");
   
   // Initialize OLED
   Serial.println("Initializing OLED...");
   u8g2.begin();
   u8g2.clearBuffer();
   u8g2.setFont(u8g2_font_ncenB08_tr);
   u8g2.drawStr(0, 15, "Secure Receiver");
   u8g2.drawStr(0, 30, "Starting...");
   u8g2.sendBuffer();
   Serial.println("OLED initialized!");
   
   delay(2000);
   
   // Connect to WiFi
   setup_wifi();
   
   // Configure MQTT
   client.setServer(mqtt_server, mqtt_port);
   client.setCallback(callback);
   client.setBufferSize(512);
   
   Serial.println("Setup complete!");
   statusMsg = "Waiting for data";
   updateDisplay();
 }
 
 void updateDisplay() {
   u8g2.clearBuffer();
   
   if (!dataReceived) {
     // Waiting screen
     u8g2.setFont(u8g2_font_ncenB10_tr);
     u8g2.drawStr(10, 20, "Waiting for");
     u8g2.drawStr(5, 40, "encrypted data");
     
     u8g2.setFont(u8g2_font_6x10_tr);
     u8g2.drawStr(0, 60, statusMsg.c_str());
   } else {
     // Data display screen
     u8g2.setFont(u8g2_font_ncenB12_tr);
     
     // Temperature
     char tempBuf[20];
     sprintf(tempBuf, "Temp: %.1fC", currentTemp);
     u8g2.drawStr(0, 20, tempBuf);
     
     // Humidity
     char humBuf[20];
     sprintf(humBuf, "Humid: %.1f%%", currentHumidity);
     u8g2.drawStr(0, 40, humBuf);
     
     // Message count
     u8g2.setFont(u8g2_font_6x10_tr);
     char countBuf[30];
     sprintf(countBuf, "Messages: %d", msgCount);
     u8g2.drawStr(0, 60, countBuf);
   }
   
   u8g2.sendBuffer();
 }
 
 void setup_wifi() {
   Serial.print("Connecting to WiFi: ");
   Serial.println(ssid);
   
   u8g2.clearBuffer();
   u8g2.setFont(u8g2_font_ncenB08_tr);
   u8g2.drawStr(0, 15, "WiFi Connecting");
   u8g2.drawStr(0, 30, ssid);
   u8g2.sendBuffer();
   
   WiFi.mode(WIFI_STA);
   WiFi.begin(ssid, password);
   
   int attempts = 0;
   while (WiFi.status() != WL_CONNECTED && attempts < 60) {
     delay(500);
     Serial.print(".");
     
     // Show progress dots
     u8g2.clearBuffer();
     u8g2.setFont(u8g2_font_ncenB08_tr);
     u8g2.drawStr(0, 15, "WiFi Connecting");
     String dots = "";
     for (int i = 0; i < (attempts % 4); i++) {
       dots += ".";
     }
     u8g2.drawStr(0, 30, dots.c_str());
     u8g2.sendBuffer();
     
     attempts++;
   }
   
   if (WiFi.status() == WL_CONNECTED) {
     Serial.println("\nWiFi connected!");
     Serial.print("IP: ");
     Serial.println(WiFi.localIP());
     
     u8g2.clearBuffer();
     u8g2.setFont(u8g2_font_ncenB08_tr);
     u8g2.drawStr(0, 15, "WiFi Connected");
     u8g2.setFont(u8g2_font_6x10_tr);
     String ipStr = "IP: " + WiFi.localIP().toString();
     u8g2.drawStr(0, 35, ipStr.c_str());
     u8g2.sendBuffer();
     delay(2000);
     
     statusMsg = "WiFi OK";
   } else {
     Serial.println("\nWiFi FAILED!");
     u8g2.clearBuffer();
     u8g2.setFont(u8g2_font_ncenB10_tr);
     u8g2.drawStr(0, 20, "WiFi FAILED!");
     u8g2.drawStr(0, 40, "Check settings");
     u8g2.sendBuffer();
     while(1) delay(1000);
   }
 }
 
 void reconnect() {
   int attempts = 0;
   while (!client.connected() && attempts < 3) {
     Serial.print("MQTT connecting...");
     
     u8g2.clearBuffer();
     u8g2.setFont(u8g2_font_ncenB08_tr);
     u8g2.drawStr(0, 20, "MQTT Connecting");
     u8g2.sendBuffer();
     
     String clientId = "RX-OLED-";
     clientId += String(random(0xffff), HEX);
     
     if (client.connect(clientId.c_str())) {
       Serial.println("OK!");
       
       client.subscribe(mqtt_topic);
       Serial.print("Subscribed to: ");
       Serial.println(mqtt_topic);
       
       u8g2.clearBuffer();
       u8g2.setFont(u8g2_font_ncenB08_tr);
       u8g2.drawStr(0, 15, "MQTT Connected");
       u8g2.drawStr(0, 30, "Subscribed");
       u8g2.sendBuffer();
       delay(2000);
       
       statusMsg = "MQTT OK";
       
     } else {
       Serial.print("FAILED! rc=");
       Serial.println(client.state());
       
       u8g2.clearBuffer();
       u8g2.setFont(u8g2_font_6x10_tr);
       u8g2.drawStr(0, 20, "MQTT Failed!");
       String rcStr = "RC: " + String(client.state());
       u8g2.drawStr(0, 35, rcStr.c_str());
       u8g2.sendBuffer();
       
       attempts++;
       delay(2000);
     }
   }
 }
 
 String decryptData(String encrypted) {
   String decrypted = "";
   int keyLen = strlen(encryptionKey);
   
   for (int i = 0; i < encrypted.length(); i += 2) {
     String hexByte = encrypted.substring(i, i + 2);
     char encChar = (char)strtol(hexByte.c_str(), NULL, 16);
     char decChar = encChar ^ encryptionKey[(i/2) % keyLen];
     decrypted += decChar;
   }
   
   return decrypted;
 }
 
 void callback(char* topic, byte* payload, unsigned int length) {
   msgCount++;
   
   String message = "";
   for (unsigned int i = 0; i < length; i++) {
     message += (char)payload[i];
   }
   
   Serial.println("\n========== NEW MESSAGE ==========");
   Serial.print("Count: ");
   Serial.println(msgCount);
   Serial.print("Encrypted: ");
   Serial.println(message);
   
   // Show decrypting message
   u8g2.clearBuffer();
   u8g2.setFont(u8g2_font_ncenB10_tr);
   u8g2.drawStr(10, 25, "Decrypting");
   String msgStr = "Msg #" + String(msgCount);
   u8g2.drawStr(30, 45, msgStr.c_str());
   u8g2.sendBuffer();
   
   delay(300);
   
   String decrypted = decryptData(message);
   Serial.print("Decrypted: ");
   Serial.println(decrypted);
   
   int tempStart = decrypted.indexOf("T:") + 2;
   int tempEnd = decrypted.indexOf(",");
   int humStart = decrypted.indexOf("H:") + 2;
   
   if (tempStart > 1 && tempEnd > tempStart && humStart > 1) {
     String tempStr = decrypted.substring(tempStart, tempEnd);
     String humStr = decrypted.substring(humStart);
     
     currentTemp = tempStr.toFloat();
     currentHumidity = humStr.toFloat();
     
     Serial.print("Temperature: ");
     Serial.print(currentTemp);
     Serial.println("°C");
     Serial.print("Humidity: ");
     Serial.print(currentHumidity);
     Serial.println("%");
     
     lastReceived = millis();
     dataReceived = true;
     
     updateDisplay();
     
   } else {
     Serial.println("ERROR: Parse failed!");
     
     u8g2.clearBuffer();
     u8g2.setFont(u8g2_font_ncenB08_tr);
     u8g2.drawStr(5, 25, "Decryption");
     u8g2.drawStr(20, 45, "Error!");
     u8g2.sendBuffer();
   }
   
   Serial.println("=================================\n");
 }
 
 void loop() {
   if (!client.connected()) {
     reconnect();
   }
   client.loop();
   
   // Update display if no data for 30 seconds
   if (dataReceived && (millis() - lastReceived > 30000)) {
     u8g2.clearBuffer();
     u8g2.setFont(u8g2_font_ncenB08_tr);
     u8g2.drawStr(5, 20, "No data for 30s");
     u8g2.drawStr(10, 40, "Check sender");
     u8g2.sendBuffer();
     dataReceived = false;
   }
   
   // Refresh display every 5 seconds
   static unsigned long lastUpdate = 0;
   if (millis() - lastUpdate > 5000) {
     lastUpdate = millis();
     if (!dataReceived) {
       updateDisplay();
     }
   }
   
   yield();
 }