#include <ESPmDNS.h>
#include <esp_http_server.h>
#include "wifi_local.h"

// HTTP runs in its own task. Only the motor loop may accept a destination.
struct WebMove { uint32_t id, expires; uint8_t digit; };
struct WebReply { uint32_t id; bool accepted; };
static QueueHandle_t moves, replies;
static std::atomic<int> webState{0}; // 0 busy, 1 ready, 2 fault
static char nonce[33];
static uint32_t requestId;

static void renewNonce() {
  for (int i=0; i<4; ++i) snprintf(nonce+i*8, 9, "%08lx", (unsigned long)esp_random());
}

static bool authorizedWeb(httpd_req_t *req) {
  char key[sizeof(WEB_KEY)] = {};
  if (httpd_req_get_hdr_value_str(req, "X-Bote-Key", key, sizeof(key)) == ESP_OK &&
      strcmp(key, WEB_KEY) == 0) return true;
  httpd_resp_set_status(req, "403 Forbidden");
  httpd_resp_sendstr(req, "Acceso denegado");
  return false;
}

static esp_err_t webStatus(httpd_req_t *req) {
  if (!authorizedWeb(req)) return ESP_OK;
  const int stateNow=webState.load();
  char body[140];
  snprintf(body,sizeof(body),"{\"device\":\"ecotecnia-esp32\",\"state\":\"%s\",\"nonce\":\"%s\"}",
           stateNow==1 ? "LISTO" : stateNow==2 ? "FALLA" : "OCUPADO", nonce);
  httpd_resp_set_type(req,"application/json");
  httpd_resp_set_hdr(req,"Cache-Control","no-store");
  return httpd_resp_sendstr(req,body);
}

static esp_err_t webMove(httpd_req_t *req) {
  if (!authorizedWeb(req)) return ESP_OK;
  char token[33] = {}, digit;
  if (req->content_len!=1 || httpd_req_recv(req,&digit,1)!=1 || digit<'1' || digit>'4' ||
      httpd_req_get_hdr_value_str(req,"X-Bote-Nonce",token,sizeof(token))!=ESP_OK ||
      strcmp(token,nonce)!=0) {
    httpd_resp_set_status(req,"409 Conflict");
    return httpd_resp_sendstr(req,"VENCIDA");
  }
  renewNonce();
  WebMove cmd{++requestId, millis()+400, static_cast<uint8_t>(digit-'0')};
  if (webState.load()!=1 || xQueueSend(moves,&cmd,0)!=pdTRUE)
    return httpd_resp_sendstr(req,"OCUPADO");
  WebReply reply;
  const uint32_t start=millis();
  while (millis()-start<600) {
    if (xQueueReceive(replies,&reply,pdMS_TO_TICKS(20))==pdTRUE && reply.id==cmd.id)
      return httpd_resp_sendstr(req,reply.accepted?"ACEPTADA":"OCUPADO");
  }
  return httpd_resp_sendstr(req,"SIN_CONFIRMACION");
}

static void handleWebMotor() {
  webState.store(state==State::IDLE ? 1 : state==State::FAULT ? 2 : 0);
  WebMove cmd;
  if (moves && xQueueReceive(moves,&cmd,0)==pdTRUE) {
    bool ok=(int32_t)(cmd.expires-millis())>0 && acceptPositionCommand(cmd.digit);
    if (ok) webState.store(0);
    WebReply reply{cmd.id,ok};
    xQueueOverwrite(replies,&reply);
  }
}

static void startWebMotor() {
  moves=xQueueCreate(1,sizeof(WebMove));
  replies=xQueueCreate(1,sizeof(WebReply));
  if (!moves || !replies) return;
  renewNonce();
  WiFi.setHostname("ecotecnia-motor");
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID,WIFI_PASSWORD);
  httpd_config_t config=HTTPD_DEFAULT_CONFIG();
  config.recv_wait_timeout=1;
  config.send_wait_timeout=1;
  httpd_handle_t server=nullptr;
  if (httpd_start(&server,&config)!=ESP_OK) return;
  httpd_uri_t statusUri={}; statusUri.uri="/status"; statusUri.method=HTTP_GET; statusUri.handler=webStatus;
  httpd_uri_t moveUri={}; moveUri.uri="/move"; moveUri.method=HTTP_POST; moveUri.handler=webMove;
  httpd_register_uri_handler(server,&statusUri);
  httpd_register_uri_handler(server,&moveUri);
  MDNS.begin("ecotecnia-motor");
}
