# Agente de aproximación de MicroP

Anticipa una distancia inferior a 45 cm con un horizonte de laboratorio de 20 s. Si el pronóstico válido desciende bajo el umbral, propone encender el LED integrado del Nano durante 4 s. La propuesta caduca al llegar al instante pronosticado o a los 8 s de emitida. La política JSON, el mandato del líder, la vigencia de los sensores y la prioridad manual condicionan la orden.

El LED se inicia apagado. El firmware lo apaga al terminar la duración o ante la pérdida de latido por 60 s. SQLite conserva el intento y el acuse. El informe contrasta la predicción con la primera distancia válida en el horizonte más una tolerancia de 0,75 s, cuando existe.

El modo por reglas funciona con el modelo y políticas en caché durante un corte de internet. Los resultados pendientes se publican cuando vuelve el enlace.
