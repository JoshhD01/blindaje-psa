Problema central: Yuma Pay detecta el fraude después de que el dinero sale. Una transferencia inmediata tarda segundos y no se puede reversar, mientras el motor revisa por lotes cada 15 minutos y solo una parte de las operaciones. De ahí salen casi todos los demás problemas.

1. Detección tardía y sin contexto

No califica el riesgo antes de autorizar la operación.
Usa 140 reglas estáticas que el equipo ajusta a mano después de cada incidente, así que siempre llega tarde.
No analiza el comportamiento del usuario, el dispositivo ni la red de cuentas, por eso las cuentas mula no se detectan.
Los casos confirmados no vuelven al motor, así que el sistema no aprende.

2. Autenticación débil después de abrir la cuenta

El OTP por SMS queda anulado con la duplicación de SIM (SIM swapping).
La biometría solo se usa al abrir la cuenta. Después, la toma de cuenta por phishing o falso asesor no encuentra ningún control.
La señal típica de una toma de cuenta es: dispositivo nuevo, luego cambio de clave o de celular, luego una transferencia grande. Hoy nadie relaciona esos eventos entre sí.

3. Colapso operativo

Hay 4.000 alertas diarias y el 92 % son falsas, unas 3.680.
Los 12 analistas revisan cerca de 1.330, unas 110 por persona al día. Quedan unas 2.670 alertas diarias sin revisar.
Trabajan con hojas de cálculo y llamadas, y hay menos analistas justo en los picos (noches, fines de semana, oleadas de phishing).

4. Daño al cliente y al negocio

Hay bloqueos a usuarios legítimos, 6.500 reclamos al mes y respuestas que tardan hasta 15 días hábiles.
Las pérdidas son de COP 13.800 M al año (las cifras del caso cuadran), con riesgo ante la Superintendencia Financiera y el crecimiento frenado.

Lo que el caso no dice explícitamente y te da ventaja en la propuesta

Desbalance extremo: son 75 fraudes entre 1,8 M de transacciones diarias, más o menos 1 de cada 24.000. La exactitud (accuracy) no sirve como medida. Hay que medir precisión, recall y PR-AUC.
Etiquetas sesgadas: solo se confirma fraude en lo que alguien revisó. Como 2/3 de las alertas nunca se miran, los datos tienen fraude sin etiquetar.
La meta es exigente: pasar de 92 % a 60 % de falsos positivos significa subir la precisión de 8 % a 40 %, es decir, 5 veces más. Con mover el umbral no alcanza, hace falta un mejor modelo.
Sin fricción, pero con más seguridad: la decisión no puede ser solo aprobar o bloquear. Se necesita un nivel intermedio que pida verificación extra solo en riesgo medio, y el bloqueo definitivo siempre pasa por un analista.
Explicable y sin discriminar: no se pueden usar región, edad ni ingresos, y hay que vigilar variables que los reemplacen indirectamente, como la ciudad del dispositivo.
Latencia: analizar la red de cuentas no cabe en 300 ms en línea, así que hay que precalcular esas variables. El pico es de 150 transacciones por segundo, unas 7 veces el promedio de ~21.
Confidencialidad: la demo no puede mostrar reglas, umbrales ni modalidades reales.