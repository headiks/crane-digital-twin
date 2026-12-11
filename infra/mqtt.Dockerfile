FROM eclipse-mosquitto:2.0
COPY infra/mosquitto.conf /mosquitto/config/mosquitto.conf
COPY infra/mosquitto.acl /mosquitto/config/acl
COPY infra/mqtt-entrypoint.sh /mqtt-entrypoint.sh
RUN sed -i 's/\r$//' /mqtt-entrypoint.sh && chmod +x /mqtt-entrypoint.sh
ENTRYPOINT ["/mqtt-entrypoint.sh"]
