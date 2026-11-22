# Reglas duras de BLINDAJE PSA. Equivalentes a blindaje/rules.py (evaluate_rules).
# Entrada: {"txn": {...}, "f": {"dest_en_lista", "min_desde_cambio_sim", "fallidos_1h", "dest_victimas_nuevas_24h"}}
# Umbrales: data.blindaje_cfg (policies/data.json, confidencial; ejemplo en config/opa-data.example.json)
# Para agregar una regla: escribirla aquí y en rules.py, su prueba en blindaje_test.rego y en
# tests/test_rules_decision.py, y su texto en RULE_TEXT (blindaje/rules.py).
package blindaje

import rego.v1

cfg := data.blindaje_cfg

salida if input.txn.tipo_operacion in cfg.salidas

lista_rechaza if input.txn.tipo_destino in cfg.lista_rechazar_tipos_destino

candidatas contains {"id": "LISTA_RESTRICTIVA", "accion": "rechazar"} if {
	input.f.dest_en_lista == 1
	lista_rechaza
}

candidatas contains {"id": "LISTA_RESTRICTIVA", "accion": "desafiar"} if {
	input.f.dest_en_lista == 1
	not lista_rechaza
}

sim_reciente if input.txn.cambio_sim_48h == 1

sim_reciente if input.f.min_desde_cambio_sim <= cfg.sim_ventana_min

candidatas contains {"id": "SIM_RECIENTE", "accion": "retener"} if {
	salida
	sim_reciente
	input.txn.dispositivo_nuevo == 1
	input.txn.monto_cop >= cfg.sim_monto_min
}

candidatas contains {"id": "DISPOSITIVO_Y_DESTINO_NUEVOS", "accion": "desafiar"} if {
	salida
	input.txn.dispositivo_nuevo == 1
	input.txn.destino_nuevo == 1
	input.txn.monto_cop >= cfg.dispositivo_destino_monto_min
}

candidatas contains {"id": "CLAVE_Y_DESTINO_NUEVO", "accion": "desafiar"} if {
	salida
	input.txn.cambio_clave_24h == 1
	input.txn.destino_nuevo == 1
	input.txn.monto_cop >= cfg.clave_destino_monto_min
}

candidatas contains {"id": "INTENTOS_FALLIDOS", "accion": "desafiar"} if {
	salida
	input.f.fallidos_1h >= cfg.fallidos_1h_min
}

candidatas contains {"id": "RED_MULA", "accion": "desafiar"} if {
	salida
	input.txn.destino_nuevo == 1
	input.f.dest_victimas_nuevas_24h >= cfg.red_victimas_min
}

# Reglas desactivadas por la administración (doble aprobación): no generan acciones.
inactivas := object.get(cfg, "reglas_inactivas", [])

acciones := {a | some a in candidatas; not a.id in inactivas}

decision := {"acciones": acciones, "version": cfg.version}
