"""
Secure IoT Dashboard with Email Notifications
Real-time monitoring with encryption support and threshold alerts
Displays temperature and humidity data from ESP8266 sensors
"""

import sys
import json
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import paho.mqtt.client as mqtt
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                             QHBoxLayout, QLabel, QGroupBox, QPushButton, 
                             QTextEdit, QLineEdit, QSpinBox, QCheckBox, QFormLayout)
from PyQt5.QtCore import QTimer, Qt, pyqtSignal, QObject, QThread
from PyQt5.QtGui import QFont, QPalette, QColor
import pyqtgraph as pg
from datetime import datetime, timedelta
from collections import deque

# MQTT Configuration
MQTT_BROKER = "broker.hivemq.com"
MQTT_PORT = 1883
MQTT_TOPIC = "secure/iot/sensor"

# Encryption Key (must match ESP8266)
ENCRYPTION_KEY = "MySecretKey12345"

# Data storage
MAX_DATA_POINTS = 100

# Default Thresholds
DEFAULT_TEMP_HIGH = 30.0
DEFAULT_TEMP_LOW = 15.0
DEFAULT_HUMID_HIGH = 70.0
DEFAULT_HUMID_LOW = 30.0

# Email cooldown (seconds) - prevent spam
EMAIL_COOLDOWN = 300  # 5 minutes


class EmailNotifier(QObject):
    """Email notification handler"""
    notification_sent = pyqtSignal(str)
    notification_failed = pyqtSignal(str)
    
    def __init__(self):
        super().__init__()
        self.smtp_server = ""
        self.smtp_port = 587
        self.sender_email = ""
        self.sender_password = ""
        self.recipient_email = ""
        self.enabled = False
        
        # Track last notification time to prevent spam
        self.last_temp_high_alert = None
        self.last_temp_low_alert = None
        self.last_humid_high_alert = None
        self.last_humid_low_alert = None
    
    def configure(self, smtp_server, smtp_port, sender_email, sender_password, recipient_email):
        """Configure email settings"""
        self.smtp_server = smtp_server
        self.smtp_port = smtp_port
        self.sender_email = sender_email
        self.sender_password = sender_password
        self.recipient_email = recipient_email
    
    def can_send_alert(self, alert_type):
        """Check if enough time has passed since last alert"""
        now = datetime.now()
        last_alert_map = {
            'temp_high': self.last_temp_high_alert,
            'temp_low': self.last_temp_low_alert,
            'humid_high': self.last_humid_high_alert,
            'humid_low': self.last_humid_low_alert
        }
        
        last_alert = last_alert_map.get(alert_type)
        
        if last_alert is None:
            return True
        
        time_diff = (now - last_alert).total_seconds()
        return time_diff >= EMAIL_COOLDOWN
    
    def update_alert_time(self, alert_type):
        """Update the last alert timestamp"""
        now = datetime.now()
        if alert_type == 'temp_high':
            self.last_temp_high_alert = now
        elif alert_type == 'temp_low':
            self.last_temp_low_alert = now
        elif alert_type == 'humid_high':
            self.last_humid_high_alert = now
        elif alert_type == 'humid_low':
            self.last_humid_low_alert = now
    
    def send_alert(self, alert_type, value, threshold):
        """Send email alert"""
        if not self.enabled or not all([self.smtp_server, self.sender_email, 
                                       self.sender_password, self.recipient_email]):
            return
        
        if not self.can_send_alert(alert_type):
            self.notification_sent.emit(f"Alert suppressed (cooldown): {alert_type}")
            return
        
        try:
            # Create message
            msg = MIMEMultipart()
            msg['From'] = self.sender_email
            msg['To'] = self.recipient_email
            msg['Subject'] = f"⚠️ IoT Alert: {alert_type.replace('_', ' ').title()}"
            
            # Email body
            alert_messages = {
                'temp_high': f"Temperature is above threshold!\n\nCurrent: {value:.1f}°C\nThreshold: {threshold:.1f}°C",
                'temp_low': f"Temperature is below threshold!\n\nCurrent: {value:.1f}°C\nThreshold: {threshold:.1f}°C",
                'humid_high': f"Humidity is above threshold!\n\nCurrent: {value:.1f}%\nThreshold: {threshold:.1f}%",
                'humid_low': f"Humidity is below threshold!\n\nCurrent: {value:.1f}%\nThreshold: {threshold:.1f}%"
            }
            
            body = f"""
IoT Sensor Alert
================

{alert_messages.get(alert_type, 'Unknown alert')}

Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

This is an automated alert from your IoT Dashboard.
            """
            
            msg.attach(MIMEText(body, 'plain'))
            
            # Send email
            with smtplib.SMTP(self.smtp_server, self.smtp_port) as server:
                server.starttls()
                server.login(self.sender_email, self.sender_password)
                server.send_message(msg)
            
            self.update_alert_time(alert_type)
            self.notification_sent.emit(f"Alert sent: {alert_type}")
            
        except Exception as e:
            self.notification_failed.emit(f"Email failed: {str(e)}")


class MQTTWorker(QObject):
    """MQTT Worker for handling broker connection"""
    data_received = pyqtSignal(float, float)
    status_changed = pyqtSignal(str)
    
    def __init__(self):
        super().__init__()
        self.client = mqtt.Client(client_id="Dashboard-" + str(datetime.now().timestamp()))
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message
        self.client.on_disconnect = self.on_disconnect
        
    def connect(self):
        try:
            self.status_changed.emit("Connecting to MQTT broker...")
            self.client.connect(MQTT_BROKER, MQTT_PORT, 60)
            self.client.loop_start()
        except Exception as e:
            self.status_changed.emit(f"Connection failed: {str(e)}")
    
    def on_connect(self, client, userdata, flags, rc):
        if rc == 0:
            self.status_changed.emit("Connected to MQTT broker!")
            client.subscribe(MQTT_TOPIC)
            self.status_changed.emit(f"Subscribed to topic: {MQTT_TOPIC}")
        else:
            self.status_changed.emit(f"Connection failed with code: {rc}")
    
    def on_disconnect(self, client, userdata, rc):
        self.status_changed.emit("Disconnected from MQTT broker")
    
    def decrypt_data(self, encrypted):
        """XOR decryption"""
        try:
            decrypted = ""
            key_len = len(ENCRYPTION_KEY)
            
            # Convert hex string to bytes and decrypt
            for i in range(0, len(encrypted), 2):
                hex_byte = encrypted[i:i+2]
                enc_char = int(hex_byte, 16)
                dec_char = enc_char ^ ord(ENCRYPTION_KEY[(i//2) % key_len])
                decrypted += chr(dec_char)
            
            return decrypted
        except Exception as e:
            print(f"Decryption error: {e}")
            return None
    
    def on_message(self, client, userdata, msg):
        try:
            encrypted_data = msg.payload.decode('utf-8')
            print(f"Received encrypted: {encrypted_data}")
            
            # Decrypt data
            decrypted = self.decrypt_data(encrypted_data)
            print(f"Decrypted: {decrypted}")
            
            if decrypted:
                # Parse data format: T:25.50,H:60.30
                if "T:" in decrypted and "H:" in decrypted:
                    temp_start = decrypted.index("T:") + 2
                    temp_end = decrypted.index(",")
                    hum_start = decrypted.index("H:") + 2
                    
                    temperature = float(decrypted[temp_start:temp_end])
                    humidity = float(decrypted[hum_start:])
                    
                    self.data_received.emit(temperature, humidity)
                    self.status_changed.emit(f"Data received at {datetime.now().strftime('%H:%M:%S')}")
        except Exception as e:
            self.status_changed.emit(f"Error processing message: {str(e)}")
            print(f"Error: {e}")
    
    def disconnect(self):
        self.client.loop_stop()
        self.client.disconnect()


class IoTDashboard(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Secure IoT Dashboard - Temperature & Humidity Monitor")
        self.setGeometry(100, 100, 1400, 900)
        
        # Data storage
        self.timestamps = deque(maxlen=MAX_DATA_POINTS)
        self.temperatures = deque(maxlen=MAX_DATA_POINTS)
        self.humidities = deque(maxlen=MAX_DATA_POINTS)
        
        # Current values
        self.current_temp = 0.0
        self.current_humidity = 0.0
        self.message_count = 0
        
        # Thresholds
        self.temp_high_threshold = DEFAULT_TEMP_HIGH
        self.temp_low_threshold = DEFAULT_TEMP_LOW
        self.humid_high_threshold = DEFAULT_HUMID_HIGH
        self.humid_low_threshold = DEFAULT_HUMID_LOW
        
        # Setup Email Notifier
        self.email_notifier = EmailNotifier()
        self.email_notifier.notification_sent.connect(self.update_status)
        self.email_notifier.notification_failed.connect(self.update_status)
        
        # Setup UI
        self.setup_ui()
        
        # Setup MQTT
        self.mqtt_worker = MQTTWorker()
        self.mqtt_worker.data_received.connect(self.update_data)
        self.mqtt_worker.status_changed.connect(self.update_status)
        self.mqtt_worker.connect()
        
        # Apply dark theme
        self.apply_dark_theme()
    
    def setup_ui(self):
        # Central widget
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        
        # Title
        title = QLabel("🌡️ Secure IoT Dashboard")
        title.setFont(QFont("Arial", 24, QFont.Bold))
        title.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(title)
        
        # Top section: Current values and notifications
        top_layout = QHBoxLayout()
        
        # Left: Current values
        values_layout = QVBoxLayout()
        
        # Temperature display
        temp_group = QGroupBox("Temperature")
        temp_group.setFont(QFont("Arial", 12, QFont.Bold))
        temp_layout = QVBoxLayout()
        self.temp_label = QLabel("-- °C")
        self.temp_label.setFont(QFont("Arial", 48, QFont.Bold))
        self.temp_label.setAlignment(Qt.AlignCenter)
        self.temp_label.setStyleSheet("color: #FF6B6B;")
        temp_layout.addWidget(self.temp_label)
        temp_group.setLayout(temp_layout)
        values_layout.addWidget(temp_group)
        
        # Humidity display
        humid_group = QGroupBox("Humidity")
        humid_group.setFont(QFont("Arial", 12, QFont.Bold))
        humid_layout = QVBoxLayout()
        self.humid_label = QLabel("-- %")
        self.humid_label.setFont(QFont("Arial", 48, QFont.Bold))
        self.humid_label.setAlignment(Qt.AlignCenter)
        self.humid_label.setStyleSheet("color: #4ECDC4;")
        humid_layout.addWidget(self.humid_label)
        humid_group.setLayout(humid_layout)
        values_layout.addWidget(humid_group)
        
        top_layout.addLayout(values_layout)
        
        # Right: Notification Settings
        notif_group = QGroupBox("📧 Email Notification Settings")
        notif_group.setFont(QFont("Arial", 11, QFont.Bold))
        notif_layout = QFormLayout()
        
        # Enable notifications
        self.notif_enabled = QCheckBox("Enable Email Alerts")
        self.notif_enabled.stateChanged.connect(self.toggle_notifications)
        notif_layout.addRow("", self.notif_enabled)
        
        # SMTP Settings
        self.smtp_server_input = QLineEdit("smtp.gmail.com")
        notif_layout.addRow("SMTP Server:", self.smtp_server_input)
        
        self.smtp_port_input = QSpinBox()
        self.smtp_port_input.setRange(1, 65535)
        self.smtp_port_input.setValue(587)
        notif_layout.addRow("SMTP Port:", self.smtp_port_input)
        
        self.sender_email_input = QLineEdit()
        self.sender_email_input.setPlaceholderText("your-email@gmail.com")
        notif_layout.addRow("Sender Email:", self.sender_email_input)
        
        self.sender_password_input = QLineEdit()
        self.sender_password_input.setEchoMode(QLineEdit.Password)
        self.sender_password_input.setPlaceholderText("App password")
        notif_layout.addRow("Email Password:", self.sender_password_input)
        
        self.recipient_email_input = QLineEdit()
        self.recipient_email_input.setPlaceholderText("recipient@example.com")
        notif_layout.addRow("Recipient Email:", self.recipient_email_input)
        
        # Save email settings button
        self.save_email_btn = QPushButton("💾 Save Email Settings")
        self.save_email_btn.clicked.connect(self.save_email_settings)
        notif_layout.addRow("", self.save_email_btn)
        
        # Threshold Settings
        notif_layout.addRow(QLabel(""))  # Spacer
        threshold_label = QLabel("Threshold Settings")
        threshold_label.setFont(QFont("Arial", 10, QFont.Bold))
        notif_layout.addRow(threshold_label)
        
        self.temp_high_input = QSpinBox()
        self.temp_high_input.setRange(-50, 100)
        self.temp_high_input.setValue(int(DEFAULT_TEMP_HIGH))
        self.temp_high_input.setSuffix(" °C")
        notif_layout.addRow("Temp High:", self.temp_high_input)
        
        self.temp_low_input = QSpinBox()
        self.temp_low_input.setRange(-50, 100)
        self.temp_low_input.setValue(int(DEFAULT_TEMP_LOW))
        self.temp_low_input.setSuffix(" °C")
        notif_layout.addRow("Temp Low:", self.temp_low_input)
        
        self.humid_high_input = QSpinBox()
        self.humid_high_input.setRange(0, 100)
        self.humid_high_input.setValue(int(DEFAULT_HUMID_HIGH))
        self.humid_high_input.setSuffix(" %")
        notif_layout.addRow("Humid High:", self.humid_high_input)
        
        self.humid_low_input = QSpinBox()
        self.humid_low_input.setRange(0, 100)
        self.humid_low_input.setValue(int(DEFAULT_HUMID_LOW))
        self.humid_low_input.setSuffix(" %")
        notif_layout.addRow("Humid Low:", self.humid_low_input)
        
        # Save threshold button
        self.save_threshold_btn = QPushButton("✅ Update Thresholds")
        self.save_threshold_btn.clicked.connect(self.save_thresholds)
        notif_layout.addRow("", self.save_threshold_btn)
        
        notif_group.setLayout(notif_layout)
        top_layout.addWidget(notif_group)
        
        # Statistics
        stats_group = QGroupBox("Statistics")
        stats_group.setFont(QFont("Arial", 12, QFont.Bold))
        stats_layout = QVBoxLayout()
        self.stats_label = QLabel("Messages: 0\nMin Temp: --\nMax Temp: --\nAvg Temp: --")
        self.stats_label.setFont(QFont("Arial", 12))
        stats_layout.addWidget(self.stats_label)
        stats_group.setLayout(stats_layout)
        top_layout.addWidget(stats_group)
        
        main_layout.addLayout(top_layout)
        
        # Graphs
        graph_layout = QHBoxLayout()
        
        # Temperature graph
        self.temp_graph = pg.PlotWidget(title="Temperature History")
        self.temp_graph.setLabel('left', 'Temperature', units='°C')
        self.temp_graph.setLabel('bottom', 'Time', units='s')
        self.temp_graph.showGrid(x=True, y=True)
        self.temp_curve = self.temp_graph.plot(pen=pg.mkPen(color='#FF6B6B', width=3))
        
        # Add threshold lines to temperature graph
        self.temp_high_line = pg.InfiniteLine(pos=self.temp_high_threshold, angle=0, 
                                              pen=pg.mkPen(color='red', width=2, style=Qt.DashLine))
        self.temp_low_line = pg.InfiniteLine(pos=self.temp_low_threshold, angle=0, 
                                             pen=pg.mkPen(color='blue', width=2, style=Qt.DashLine))
        self.temp_graph.addItem(self.temp_high_line)
        self.temp_graph.addItem(self.temp_low_line)
        
        graph_layout.addWidget(self.temp_graph)
        
        # Humidity graph
        self.humid_graph = pg.PlotWidget(title="Humidity History")
        self.humid_graph.setLabel('left', 'Humidity', units='%')
        self.humid_graph.setLabel('bottom', 'Time', units='s')
        self.humid_graph.showGrid(x=True, y=True)
        self.humid_curve = self.humid_graph.plot(pen=pg.mkPen(color='#4ECDC4', width=3))
        
        # Add threshold lines to humidity graph
        self.humid_high_line = pg.InfiniteLine(pos=self.humid_high_threshold, angle=0, 
                                               pen=pg.mkPen(color='red', width=2, style=Qt.DashLine))
        self.humid_low_line = pg.InfiniteLine(pos=self.humid_low_threshold, angle=0, 
                                              pen=pg.mkPen(color='blue', width=2, style=Qt.DashLine))
        self.humid_graph.addItem(self.humid_high_line)
        self.humid_graph.addItem(self.humid_low_line)
        
        graph_layout.addWidget(self.humid_graph)
        
        main_layout.addLayout(graph_layout)
        
        # Status and controls
        controls_layout = QHBoxLayout()
        
        # Status display
        status_group = QGroupBox("Status")
        status_layout = QVBoxLayout()
        self.status_text = QTextEdit()
        self.status_text.setReadOnly(True)
        self.status_text.setMaximumHeight(100)
        self.status_text.setFont(QFont("Courier", 9))
        status_layout.addWidget(self.status_text)
        status_group.setLayout(status_layout)
        controls_layout.addWidget(status_group)
        
        # Control buttons
        button_group = QGroupBox("Controls")
        button_layout = QVBoxLayout()
        
        self.clear_btn = QPushButton("Clear Data")
        self.clear_btn.clicked.connect(self.clear_data)
        button_layout.addWidget(self.clear_btn)
        
        self.export_btn = QPushButton("Export CSV")
        self.export_btn.clicked.connect(self.export_data)
        button_layout.addWidget(self.export_btn)
        
        self.test_email_btn = QPushButton("🧪 Test Email")
        self.test_email_btn.clicked.connect(self.test_email)
        button_layout.addWidget(self.test_email_btn)
        
        button_group.setLayout(button_layout)
        controls_layout.addWidget(button_group)
        
        main_layout.addLayout(controls_layout)
    
    def apply_dark_theme(self):
        """Apply dark theme to the dashboard"""
        palette = QPalette()
        palette.setColor(QPalette.Window, QColor(53, 53, 53))
        palette.setColor(QPalette.WindowText, Qt.white)
        palette.setColor(QPalette.Base, QColor(25, 25, 25))
        palette.setColor(QPalette.AlternateBase, QColor(53, 53, 53))
        palette.setColor(QPalette.ToolTipBase, Qt.white)
        palette.setColor(QPalette.ToolTipText, Qt.white)
        palette.setColor(QPalette.Text, Qt.white)
        palette.setColor(QPalette.Button, QColor(53, 53, 53))
        palette.setColor(QPalette.ButtonText, Qt.white)
        palette.setColor(QPalette.BrightText, Qt.red)
        palette.setColor(QPalette.Link, QColor(42, 130, 218))
        palette.setColor(QPalette.Highlight, QColor(42, 130, 218))
        palette.setColor(QPalette.HighlightedText, Qt.black)
        self.setPalette(palette)
        
        # Set graph background colors
        self.temp_graph.setBackground('#1a1a1a')
        self.humid_graph.setBackground('#1a1a1a')
    
    def toggle_notifications(self, state):
        """Enable or disable notifications"""
        self.email_notifier.enabled = (state == Qt.Checked)
        status = "enabled" if self.email_notifier.enabled else "disabled"
        self.update_status(f"Email notifications {status}")
    
    def save_email_settings(self):
        """Save email configuration"""
        self.email_notifier.configure(
            self.smtp_server_input.text(),
            self.smtp_port_input.value(),
            self.sender_email_input.text(),
            self.sender_password_input.text(),
            self.recipient_email_input.text()
        )
        self.update_status("Email settings saved")
    
    def save_thresholds(self):
        """Update threshold values"""
        self.temp_high_threshold = float(self.temp_high_input.value())
        self.temp_low_threshold = float(self.temp_low_input.value())
        self.humid_high_threshold = float(self.humid_high_input.value())
        self.humid_low_threshold = float(self.humid_low_input.value())
        
        # Update threshold lines on graphs
        self.temp_high_line.setPos(self.temp_high_threshold)
        self.temp_low_line.setPos(self.temp_low_threshold)
        self.humid_high_line.setPos(self.humid_high_threshold)
        self.humid_low_line.setPos(self.humid_low_threshold)
        
        self.update_status("Thresholds updated")
    
    def check_thresholds(self, temperature, humidity):
        """Check if values exceed thresholds and send alerts"""
        # Temperature alerts
        if temperature > self.temp_high_threshold:
            self.email_notifier.send_alert('temp_high', temperature, self.temp_high_threshold)
            self.temp_label.setStyleSheet("color: #FF0000; background-color: rgba(255,0,0,0.2);")
        elif temperature < self.temp_low_threshold:
            self.email_notifier.send_alert('temp_low', temperature, self.temp_low_threshold)
            self.temp_label.setStyleSheet("color: #00BFFF; background-color: rgba(0,191,255,0.2);")
        else:
            self.temp_label.setStyleSheet("color: #FF6B6B;")
        
        # Humidity alerts
        if humidity > self.humid_high_threshold:
            self.email_notifier.send_alert('humid_high', humidity, self.humid_high_threshold)
            self.humid_label.setStyleSheet("color: #FF0000; background-color: rgba(255,0,0,0.2);")
        elif humidity < self.humid_low_threshold:
            self.email_notifier.send_alert('humid_low', humidity, self.humid_low_threshold)
            self.humid_label.setStyleSheet("color: #00BFFF; background-color: rgba(0,191,255,0.2);")
        else:
            self.humid_label.setStyleSheet("color: #4ECDC4;")
    
    def test_email(self):
        """Send a test email"""
        self.save_email_settings()  # Save current settings first
        if self.email_notifier.enabled:
            self.email_notifier.send_alert('temp_high', 35.0, 30.0)
        else:
            self.update_status("Enable notifications first to test email")
    
    def update_data(self, temperature, humidity):
        """Update dashboard with new sensor data"""
        self.message_count += 1
        self.current_temp = temperature
        self.current_humidity = humidity
        
        # Check thresholds and send alerts if needed
        self.check_thresholds(temperature, humidity)
        
        # Update timestamp (relative time)
        if len(self.timestamps) == 0:
            self.timestamps.append(0)
        else:
            self.timestamps.append(self.timestamps[-1] + 5)  # Assuming 5s interval
        
        self.temperatures.append(temperature)
        self.humidities.append(humidity)
        
        # Update labels
        self.temp_label.setText(f"{temperature:.1f} °C")
        self.humid_label.setText(f"{humidity:.1f} %")
        
        # Update statistics
        if len(self.temperatures) > 0:
            stats_text = f"Messages: {self.message_count}\n"
            stats_text += f"Min Temp: {min(self.temperatures):.1f}°C\n"
            stats_text += f"Max Temp: {max(self.temperatures):.1f}°C\n"
            stats_text += f"Avg Temp: {sum(self.temperatures)/len(self.temperatures):.1f}°C"
            self.stats_label.setText(stats_text)
        
        # Update graphs
        self.temp_curve.setData(list(self.timestamps), list(self.temperatures))
        self.humid_curve.setData(list(self.timestamps), list(self.humidities))
    
    def update_status(self, message):
        """Update status text"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.status_text.append(f"[{timestamp}] {message}")
        
        # Auto-scroll to bottom
        scrollbar = self.status_text.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())
    
    def clear_data(self):
        """Clear all stored data"""
        self.timestamps.clear()
        self.temperatures.clear()
        self.humidities.clear()
        self.message_count = 0
        
        self.temp_label.setText("-- °C")
        self.humid_label.setText("-- %")
        self.temp_label.setStyleSheet("color: #FF6B6B;")
        self.humid_label.setStyleSheet("color: #4ECDC4;")
        self.stats_label.setText("Messages: 0\nMin Temp: --\nMax Temp: --\nAvg Temp: --")
        
        self.temp_curve.setData([], [])
        self.humid_curve.setData([], [])
        
        self.update_status("Data cleared")
    
    def export_data(self):
        """Export data to CSV file"""
        try:
            filename = f"iot_data_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
            with open(filename, 'w') as f:
                f.write("Timestamp,Temperature(C),Humidity(%)\n")
                for i in range(len(self.timestamps)):
                    f.write(f"{self.timestamps[i]},{self.temperatures[i]},{self.humidities[i]}\n")
            
            self.update_status(f"Data exported to {filename}")
        except Exception as e:
            self.update_status(f"Export failed: {str(e)}")
    
    def closeEvent(self, event):
        """Clean up on window close"""
        self.mqtt_worker.disconnect()
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')  # Modern look
    
    dashboard = IoTDashboard()
    dashboard.show()
    
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
