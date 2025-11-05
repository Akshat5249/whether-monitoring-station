/*
 * Secure IoT Sender - ESP8266
 * Reads DHT sensor, encrypts data, publishes to MQTT
 */

 #include <ESP8266WiFi.h>
 #include <PubSubClient.h>
 #include <DHT.h>
 #include <Wire.h>
 #include <LiquidCrystal_I2C.h>
 #include <AES.h>
 #include <CBC.h>
 #include <Crypto.h>
 
 // WiFi Credentials
 const char* ssid = "YOUR_WIFI_SSID";
 const char* password = "YOUR_WIFI_PASSWORD";
 
 // MQTT Broker (Use a free broker or your own)
 const char* mqtt_server = "broker.hivemq.com"; // Free public broker
 const int mqtt_port = 1883;
 const char* mqtt_topic = "secure/iot/sensor";
 
 // AES Encryption Key (16 bytes for AES-128)
 // IMPORTANT: Use the SAME key on both sender and receiver
 uint8_t aes_key[16] = {
   0x2B, 0x7E, 0x15, 0x16, 0x28, 0xAE, 0xD2, 0xA6,
   0xAB, 0xF7, 0x15, 0x88, 0x09, 0xCF, 0x4F, 0x3C
 };
 
 // Initialization Vector for CBC mode
 uint8_t aes_iv[16] = {
   0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07,
   0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x0E, 0x0F
 };
 
 // DHT Sensor Configuration
 #define DHTPIN 2          // GPIO2 (D4)
 #define DHTTYPE DHT11     // Change to DHT22 if using DHT22
 DHT dht(DHTPIN, DHTTYPE);
 
 // LCD Configuration (I2C address usually 0x27 or 0x3F)
 LiquidCrystal_I2C lcd(0x27, 16, 2);
 
 // WiFi and MQTT clients
 WiFiClient espClient;
 PubSubClient client(espClient);
 
 // AES Cipher
 CBC<AES128> aes128;
 
 // Timing
 unsigned long lastMsg = 0;
 const long interval = 5000; // Send data every 5 seconds
 
 void setup() {
   Serial.begin(115200);
   delay(100);
   
   // Initialize LCD
   lcd.init();
   lcd.backlight();
   lcd.clear();
   lcd.setCursor(0, 0);
   lcd.print("Secure Sender");
   lcd.setCursor(0, 1);
   lcd.print("Initializing...");
   
   // Initialize DHT sensor
   dht.begin();
   
   // Connect to WiFi
   setup_wifi();
   
   // Configure MQTT
   client.setServer(mqtt_server, mqtt_port);
   
   lcd.clear();
   lcd.setCursor(0, 0);
   lcd.print("System Ready");
   delay(2000);
 }
 
 void setup_wifi() {
   delay(10);
   Serial.println();
   Serial.print("Connecting to ");
   Serial.println(ssid);
   
   lcd.clear();
   lcd.setCursor(0, 0);
   lcd.print("WiFi Connecting");
   
   WiFi.mode(WIFI_STA);
   WiFi.begin(ssid, password);
   
   int dots = 0;
   while (WiFi.status() != WL_CONNECTED) {
     delay(500);
     Serial.print(".");
     lcd.setCursor(dots % 16, 1);
     lcd.print(".");
     dots++;
   }
   
   Serial.println();
   Serial.println("WiFi connected");
   Serial.print("IP address: ");
   Serial.println(WiFi.localIP());
   
   lcd.clear();
   lcd.setCursor(0, 0);
   lcd.print("WiFi Connected");
   lcd.setCursor(0, 1);
   lcd.print(WiFi.localIP());
   delay(2000);
 }
 
 void reconnect() {
   while (!client.connected()) {
     Serial.print("Connecting to MQTT...");
     lcd.clear();
     lcd.setCursor(0, 0);
     lcd.print("MQTT Connecting");
     
     String clientId = "ESP8266Sender-";
     clientId += String(random(0xffff), HEX);
     
     if (client.connect(clientId.c_str())) {
       Serial.println("connected");
       lcd.clear();
       lcd.setCursor(0, 0);
       lcd.print("MQTT Connected");
       delay(1000);
     } else {
       Serial.print("failed, rc=");
       Serial.print(client.state());
       Serial.println(" retrying in 5s");
       lcd.setCursor(0, 1);
       lcd.print("Failed. Retry..");
       delay(5000);
     }
   }
 }
 
 String encryptData(String plaintext) {
   // Pad plaintext to multiple of 16 bytes (PKCS7 padding)
   int originalLen = plaintext.length();
   int padding = 16 - (originalLen % 16);
   
   for (int i = 0; i < padding; i++) {
     plaintext += char(padding);
   }
   
   int len = plaintext.length();
   uint8_t input[len];
   uint8_t output[len];
   
   plaintext.getBytes(input, len + 1);
   
   // Reset IV for each encryption
   uint8_t iv[16];
   memcpy(iv, aes_iv, 16);
   
   // Set encryption key and IV
   aes128.clear();
   aes128.setKey(aes_key, 16);
   aes128.setIV(iv, 16);
   
   // Encrypt
   aes128.encrypt(output, input, len);
   
   // Convert to hex string
   String encrypted = "";
   for (int i = 0; i < len; i++) {
     if (output[i] < 16) encrypted += "0";
     encrypted += String(output[i], HEX);
   }
   
   return encrypted;
 }
 
 void loop() {
   if (!client.connected()) {
     reconnect();
   }
   client.loop();
   
   unsigned long now = millis();
   if (now - lastMsg > interval) {
     lastMsg = now;
     
     // Read sensor data
     float humidity = dht.readHumidity();
     float temperature = dht.readTemperature();
     
     // Check if readings are valid
     if (isnan(humidity) || isnan(temperature)) {
       Serial.println("Failed to read from DHT sensor!");
       lcd.clear();
       lcd.setCursor(0, 0);
       lcd.print("Sensor Error!");
       lcd.setCursor(0, 1);
       lcd.print("Check wiring");
       return;
     }
     
     // Display on LCD
     lcd.clear();
     lcd.setCursor(0, 0);
     lcd.print("T:");
     lcd.print(temperature, 1);
     lcd.print("C H:");
     lcd.print(humidity, 1);
     lcd.print("%");
     
     // Create data string
     String data = "T:" + String(temperature, 2) + ",H:" + String(humidity, 2);
     
     // Encrypt data
     String encryptedData = encryptData(data);
     
     // Publish to MQTT
     Serial.print("Publishing: ");
     Serial.println(data);
     Serial.print("Encrypted: ");
     Serial.println(encryptedData);
     
     bool published = client.publish(mqtt_topic, encryptedData.c_str());
     
     lcd.setCursor(0, 1);
     if (published) {
       lcd.print("Sent:Encrypted ");
     } else {
       lcd.print("Send Failed!   ");
     }
     
     // Brief indicator
     delay(500);
   }
 }