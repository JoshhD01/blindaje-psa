package blindaje_test

import data.blindaje
import rego.v1

base := {
	"tipo_operacion": "transferencia_inmediata", "tipo_destino": "otra_entidad", "monto_cop": 50000,
	"destino_nuevo": 0, "dispositivo_nuevo": 0, "cambio_clave_24h": 0, "cambio_sim_48h": 0,
}

f0 := {"dest_en_lista": 0, "min_desde_cambio_sim": 43200, "fallidos_1h": 0, "dest_victimas_nuevas_24h": 0}

test_operacion_normal_sin_reglas if {
	count(blindaje.decision.acciones) == 0 with input as {"txn": base, "f": f0}
}

test_lista_otra_entidad_rechaza if {
	{"id": "LISTA_RESTRICTIVA", "accion": "rechazar"} in blindaje.decision.acciones with input as {
		"txn": base, "f": object.union(f0, {"dest_en_lista": 1}),
	}
}

test_lista_cuenta_yuma_desafia if {
	{"id": "LISTA_RESTRICTIVA", "accion": "desafiar"} in blindaje.decision.acciones with input as {
		"txn": object.union(base, {"tipo_destino": "cuenta_yuma"}), "f": object.union(f0, {"dest_en_lista": 1}),
	}
}

test_sim_swap_retiene if {
	{"id": "SIM_RECIENTE", "accion": "retener"} in blindaje.decision.acciones with input as {
		"txn": object.union(base, {"cambio_sim_48h": 1, "dispositivo_nuevo": 1, "monto_cop": 5000000}), "f": f0,
	}
}

test_dispositivo_y_destino_nuevos_desafia if {
	{"id": "DISPOSITIVO_Y_DESTINO_NUEVOS", "accion": "desafiar"} in blindaje.decision.acciones with input as {
		"txn": object.union(base, {"dispositivo_nuevo": 1, "destino_nuevo": 1, "monto_cop": 5000000}), "f": f0,
	}
}

test_pago_servicios_sin_reglas if {
	count(blindaje.decision.acciones) == 0 with input as {
		"txn": object.union(base, {
			"tipo_operacion": "pago_servicios", "tipo_destino": "servicio",
			"dispositivo_nuevo": 1, "destino_nuevo": 1, "cambio_sim_48h": 1, "monto_cop": 5000000,
		}),
		"f": object.union(f0, {"fallidos_1h": 9}),
	}
}

test_red_mula_desafia if {
	{"id": "RED_MULA", "accion": "desafiar"} in blindaje.decision.acciones with input as {
		"txn": object.union(base, {"destino_nuevo": 1}), "f": object.union(f0, {"dest_victimas_nuevas_24h": 7}),
	}
}

test_red_mula_no_aplica_a_destino_conocido if {
	count(blindaje.decision.acciones) == 0 with input as {
		"txn": base, "f": object.union(f0, {"dest_victimas_nuevas_24h": 7}),
	}
}

test_red_mula_bajo_el_umbral if {
	count(blindaje.decision.acciones) == 0 with input as {
		"txn": object.union(base, {"destino_nuevo": 1}), "f": object.union(f0, {"dest_victimas_nuevas_24h": 2}),
	}
}

test_regla_inactiva_no_genera_acciones if {
	acc := blindaje.decision.acciones with input as {
		"txn": object.union(base, {"cambio_sim_48h": 1, "dispositivo_nuevo": 1, "destino_nuevo": 1, "monto_cop": 5000000}), "f": f0,
	}
		with data.blindaje_cfg.reglas_inactivas as ["SIM_RECIENTE"]
	every a in acc { a.id != "SIM_RECIENTE" }
	{"id": "DISPOSITIVO_Y_DESTINO_NUEVOS", "accion": "desafiar"} in acc
}
