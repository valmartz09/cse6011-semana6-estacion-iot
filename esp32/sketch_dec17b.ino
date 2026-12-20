// Estación meteorológica: BME280 por I2C (SDA=21, SCL=22)
// Envía temperatura, presión y humedad a la API cada 15 segundos.
// Usa token JWT del dispositivo obtenido en /api/auth/token.

#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <Wire.h>
#include <Adafruit_BME280.h>

#include "secrets.h"

const unsigned long INTERVALO_MS = 15000;
const unsigned long RENOVAR_TOKEN_MS = 50UL * 60UL * 1000UL;  // pedir token nuevo cada 50 min

Adafruit_BME280 bme;
WiFiClient cliente;
String token;
unsigned long tokenObtenidoMs = 0;
unsigned long ultimoEnvioMs = 0;

void conectarWiFi() {
  Serial.printf("[WiFi] Conectando a %s", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_CLAVE);
  while (WiFi.status() != WL_CONNECTED) {
    delay(250);
    Serial.print(".");
  }
  Serial.printf("\n[WiFi] Conectado. IP: %s\n", WiFi.localIP().toString().c_str());
}

// Pide el token a /api/auth/token con el sensor_id y la clave del dispositivo.
bool pedirToken() {
  HTTPClient http;
  http.setTimeout(10000);
  http.begin(cliente, String(API_URL) + "/api/auth/token");
  http.addHeader("Content-Type", "application/json");

  JsonDocument solicitud;
  solicitud["sensor_id"] = ID_SENSOR;
  solicitud["clave"] = SENSOR_CLAVE;
  String cuerpo;
  serializeJson(solicitud, cuerpo);

  int codigo = http.POST(cuerpo);
  String respuesta = codigo > 0 ? http.getString() : http.errorToString(codigo);
  http.end();

  JsonDocument datos;
  if (codigo != 200 || deserializeJson(datos, respuesta) || !datos["access_token"].is<const char*>()) {
    Serial.printf("[LOGIN] Error %d %s\n", codigo, respuesta.c_str());
    token = "";
    return false;
  }
  token = datos["access_token"].as<String>();
  tokenObtenidoMs = millis();
  Serial.println("[LOGIN] Token nuevo obtenido");
  return true;
}

// Lee el BME280. Devuelve false si el valor no es físicamente posible.
bool leerSensor(float& temp, float& presion, float& humedad) {
  temp = bme.readTemperature();
  presion = bme.readPressure() / 100.0;  // Pa a hPa
  humedad = bme.readHumidity();
  return temp > -40 && temp < 85 && humedad >= 0 && humedad <= 100 && presion > 300 && presion < 1100;
}

// Envía la lectura a /api/datos_sensor con el token.
int enviarDatos(const String& cuerpo, String& respuesta) {
  HTTPClient http;
  http.setTimeout(10000);
  http.begin(cliente, String(API_URL) + "/api/datos_sensor");
  http.addHeader("Authorization", "Bearer " + token);
  http.addHeader("Content-Type", "application/json");
  int codigo = http.POST(cuerpo);
  respuesta = codigo > 0 ? http.getString() : http.errorToString(codigo);
  http.end();
  return codigo;
}

void enviarLectura() {
  float temp, presion, humedad;
  if (!leerSensor(temp, presion, humedad)) {
    Serial.printf("[SENSOR] Lectura descartada: Temp %.2f | Humedad %.2f | Presion %.2f\n", temp, humedad, presion);
    return;
  }

  if (token.isEmpty() || millis() - tokenObtenidoMs > RENOVAR_TOKEN_MS) {
    if (!pedirToken()) return;
  }

  JsonDocument lectura;
  lectura["temp"] = temp;
  lectura["presion"] = presion;
  lectura["humedad"] = humedad;
  lectura["id_sensor"] = ID_SENSOR;
  String cuerpo;
  serializeJson(lectura, cuerpo);

  String respuesta;
  int codigo = enviarDatos(cuerpo, respuesta);
  if (codigo == 401 && pedirToken()) {  // token vencido: pedir uno nuevo y reintentar
    codigo = enviarDatos(cuerpo, respuesta);
  }
  Serial.printf("[LECTURA] Temp %.2f | Humedad %.2f | Presion %.2f -> POST %d %s\n",
                temp, humedad, presion, codigo, respuesta.c_str());
}

void setup() {
  Serial.begin(115200);
  delay(200);

  Wire.begin(21, 22);
  if (!bme.begin(0x76) && !bme.begin(0x77)) {
    Serial.println("No encuentro el BME280. Revisa los cables.");
    while (true) delay(1000);
  }
  Serial.println("BME280 OK");

  conectarWiFi();
  pedirToken();
  ultimoEnvioMs = millis() - INTERVALO_MS;  // primera lectura inmediata
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    conectarWiFi();
  }
  if (millis() - ultimoEnvioMs >= INTERVALO_MS) {
    ultimoEnvioMs = millis();
    enviarLectura();
  }
  delay(10);
}