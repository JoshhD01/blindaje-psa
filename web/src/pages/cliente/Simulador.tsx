// Simulador del cliente (/app/cliente): la app de Yuma Pay en un celular y, al lado, el panel de la demo.
// Cada envío es un POST /v1/score real; lo detenido entra a la cola del analista con id SIM-*.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Moon, Sun } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ErrorBloque } from "../../components/Comunes";
import { Escudo } from "../../components/Marco";
import { Celular, type Huella, type Pantalla } from "../../components/cliente/Celular";
import { PanelEscenario, type Ultimo } from "../../components/cliente/PanelEscenario";
import { ErrorApi } from "../../lib/api";
import { demo, type Escenario, type Modalidad, type Respuesta } from "../../lib/apiDemo";
import { usePreferencias } from "../../lib/preferencias";
import {
  SIN_CONDICIONES,
  adelantoHasta,
  antecedentesDe,
  armarTransaccion,
  destinosEnviados,
  dispositivoAlAzar,
  esMadrugada,
  estadoInicial,
  formatoFecha,
  guardarMovimientos,
  idSimulador,
  leerMovimientos,
  saldoActual,
  type Condiciones,
  type Formulario,
  type Movimiento,
} from "../../lib/simulador";

const CLAVE_CLIENTE = "blindaje.simulador.cliente";

function leerCliente(): string {
  try {
    return localStorage.getItem(CLAVE_CLIENTE) ?? "";
  } catch {
    return "";
  }
}

function guardarCliente(id: string): void {
  try {
    localStorage.setItem(CLAVE_CLIENTE, id);
  } catch {
    /* sin almacenamiento */
  }
}

const mensaje = (e: unknown) => (e instanceof Error ? e.message : "error desconocido");
const minutoAlAzar = () => 5 + Math.floor(Math.random() * 40);

export function Simulador() {
  const { tema, cambiarTema } = usePreferencias();
  const consultas = useQueryClient();
  useEffect(() => {
    document.title = "BLINDAJE PSA · Simulador del cliente";
  }, []);

  const salud = useQuery({ queryKey: ["demo", "salud"], queryFn: demo.salud, retry: false });
  const activo = salud.isSuccess;
  const catalogo = useQuery({ queryKey: ["demo", "catalogo"], queryFn: demo.catalogo, enabled: activo, staleTime: Infinity });

  const [clienteId, setClienteId] = useState(leerCliente);
  const perfil = useQuery({ queryKey: ["demo", "perfil", clienteId], queryFn: () => demo.perfil(clienteId), enabled: activo && !!clienteId, retry: false, staleTime: Infinity });
  const [errorPerfil, setErrorPerfil] = useState<string | null>(null);

  // Reloj de la demo: la hora real más un adelanto que solo crece (madrugada)
  const [adelanto, setAdelanto] = useState(0);
  const [, setTic] = useState(0);
  useEffect(() => {
    const t = window.setInterval(() => setTic((n) => n + 1), 15_000);
    return () => window.clearInterval(t);
  }, []);
  const ahora = useCallback(() => new Date(Date.now() + adelanto), [adelanto]);
  const reloj = ahora();

  const [modo, setModo] = useState<"convencional" | "sospechoso">("convencional");
  const [condiciones, setCondiciones] = useState<Condiciones>(SIN_CONDICIONES);
  const [dispositivoNuevo, setDispositivoNuevo] = useState(() => dispositivoAlAzar());
  const [escenario, setEscenario] = useState<Escenario | null>(null);
  const [generando, setGenerando] = useState(false);
  const [errorEscenario, setErrorEscenario] = useState<string | null>(null);

  const [pantalla, setPantalla] = useState<Pantalla>("inicio");
  const [form, setForm] = useState<Formulario | null>(null);
  const [respuesta, setRespuesta] = useState<Respuesta | null>(null);
  const [huella, setHuella] = useState<Huella>(null);
  const [enviando, setEnviando] = useState(false);
  const [errorEnvio, setErrorEnvio] = useState<string | null>(null);
  const [ultimo, setUltimo] = useState<Ultimo | null>(null);
  const [movimientos, setMovimientosEstado] = useState<Movimiento[]>(leerMovimientos);
  const setMovimientos = useCallback((f: (m: Movimiento[]) => Movimiento[]) => {
    setMovimientosEstado((m) => {
      const nuevo = f(m);
      guardarMovimientos(nuevo);
      return nuevo;
    });
  }, []);
  const [reiniciando, setReiniciando] = useState(false);
  const [avisoReinicio, setAvisoReinicio] = useState<string | null>(null);

  const p = perfil.data;
  const saldo = p ? saldoActual(p, movimientos) : 0;
  const propios = useMemo(() => movimientos.filter((m) => m.id_cliente === clienteId), [movimientos, clienteId]);

  const abrirCliente = useCallback((id: string) => {
    guardarCliente(id);
    setClienteId(id);
    setPantalla("inicio");
    setForm(null);
    setEscenario(null);
    setErrorPerfil(null);
  }, []);

  const clienteAlAzar = useCallback(async () => {
    try {
      const nuevo = await demo.azar();
      consultas.setQueryData(["demo", "perfil", nuevo.id_cliente], nuevo);
      abrirCliente(nuevo.id_cliente);
    } catch (e) {
      setErrorPerfil(mensaje(e));
    }
  }, [abrirCliente, consultas]);

  // Primera visita: un cliente al azar con saldo para mover
  useEffect(() => {
    if (activo && !clienteId) void clienteAlAzar();
  }, [activo, clienteId, clienteAlAzar]);
  useEffect(() => {
    if (perfil.isError) setErrorPerfil(mensaje(perfil.error));
  }, [perfil.isError, perfil.error]);

  const setMadrugada = (v: boolean) => {
    const t = ahora();
    if (v && !esMadrugada(t)) setAdelanto((a) => a + adelantoHasta(t, 3, minutoAlAzar()));
    if (!v && esMadrugada(t)) setAdelanto((a) => a + adelantoHasta(t, 9, minutoAlAzar()));
  };

  const setCondicion = (k: keyof Condiciones, v: boolean) => setCondiciones((c) => ({ ...c, [k]: v }));

  const generar = async (m: Modalidad) => {
    setGenerando(true);
    setErrorEscenario(null);
    try {
      const e = await demo.escenario(m);
      consultas.setQueryData(["demo", "perfil", e.perfil.id_cliente], e.perfil);
      guardarCliente(e.perfil.id_cliente);
      setClienteId(e.perfil.id_cliente);
      const b = e.borrador;
      setCondiciones({ sim: b.cambio_sim_48h === 1, dispositivo: b.dispositivo_nuevo === 1, clave: b.cambio_clave_24h === 1, ip: b.ip_departamento_distinto === 1 });
      if (b.dispositivo_nuevo === 1) setDispositivoNuevo(b.id_dispositivo);
      if (b.madrugada && !esMadrugada(ahora())) setAdelanto((a) => a + adelantoHasta(ahora(), 3, minutoAlAzar()));
      setForm({ tipo: b.tipo_operacion, destino: b.id_destino, monto: b.monto_cop });
      setEscenario(e);
      setRespuesta(null);
      setHuella(null);
      setErrorEnvio(null);
      setPantalla("confirmar");
    } catch (err) {
      setErrorEscenario(mensaje(err));
    } finally {
      setGenerando(false);
    }
  };

  const descartarEscenario = () => {
    setEscenario(null);
    setCondiciones(SIN_CONDICIONES);
    setPantalla("inicio");
    setForm(null);
  };

  const enviar = async () => {
    if (!p || !form) return;
    setEnviando(true);
    setErrorEnvio(null);
    try {
      const t = ahora();
      const antecedentes = escenario ? escenario.antecedentes : antecedentesDe(condiciones, dispositivoNuevo, p.dispositivo);
      const sembrados = antecedentes.length ? (await demo.sembrar(p.id_cliente, formatoFecha(t), antecedentes)).antecedentes : [];
      const txn = armarTransaccion(form, { perfil: p, saldo, condiciones, dispositivoNuevo, enviados: destinosEnviados(movimientos, p.id_cliente), ahora: t, id: idSimulador(t.getTime()) });
      const r = await demo.calificar(txn);
      setMovimientos((ms) => [{ id: r.id_transaccion, fecha_hora: txn.fecha_hora, id_cliente: p.id_cliente, tipo: form.tipo, destino: txn.id_destino, monto: txn.monto_cop, decision: r.decision, estado: estadoInicial(r.decision) }, ...ms]);
      setUltimo({ txn, respuesta: r, sembrados, esperado: escenario?.esperado ?? null, escenario: escenario?.descripcion ?? null });
      setRespuesta(r);
      setHuella(null);
      setPantalla(r.decision === "desafiar" ? "huella" : "resultado");
      if (escenario) {
        // Un escenario se usa una vez: lo siguiente vuelve a ser un cliente convencional
        setEscenario(null);
        setCondiciones(SIN_CONDICIONES);
      }
      setDispositivoNuevo(dispositivoAlAzar());
    } catch (e) {
      setErrorEnvio(mensaje(e));
    } finally {
      setEnviando(false);
    }
  };

  const onHuella = (ok: boolean) => {
    if (!respuesta) return;
    setHuella(ok ? "confirmada" : "no_fui_yo");
    setMovimientos((ms) => ms.map((m) => (m.id === respuesta.id_transaccion ? { ...m, estado: ok ? "enviado" : "no_realizado" } : m)));
    setPantalla("resultado");
  };

  const reiniciar = async () => {
    setReiniciando(true);
    setAvisoReinicio(null);
    try {
      const r = await demo.reiniciar();
      setMovimientos(() => []);
      setUltimo(null);
      setRespuesta(null);
      setEscenario(null);
      setCondiciones(SIN_CONDICIONES);
      setForm(null);
      setPantalla("inicio");
      setAvisoReinicio(r.recargado ? "Listo: estado del 1 de septiembre." : (r.nota ?? "No se pudo recargar el estado."));
    } catch (e) {
      setAvisoReinicio(`No se pudo reiniciar: ${mensaje(e)}`);
    } finally {
      setReiniciando(false);
    }
  };

  const apagado = salud.error instanceof ErrorApi && salud.error.status === 404;
  const titulo = (
    <div className="titulo">
      <div>
        <h1>Simulador del cliente</h1>
        <p className="sub">
          La app de Yuma Pay en un celular. Cada envío llega al escudo antes de autorizarse, igual que desde cualquier canal; lo detenido aparece en la cola del analista con la marca Simulador.
        </p>
      </div>
    </div>
  );

  return (
    <div className="marco">
      <header className="superior">
        <div className="container">
          <Link to="/cliente" className="marca" aria-label="BLINDAJE PSA, simulador del cliente">
            <Escudo />
            <span>BLINDAJE PSA</span>
            <span className="marca-modo">Simulador</span>
          </Link>
          <button type="button" className="btn icono sin-borde empuja" onClick={cambiarTema} aria-label={tema === "claro" ? "Usar tema oscuro" : "Usar tema claro"}>
            {tema === "claro" ? <Moon /> : <Sun />}
          </button>
        </div>
      </header>
      <div className="estado">
        <div className="container">
          <span className="aviso">Demostración con clientes sintéticos</span>
          <div className="identidad">
            <Link to="/casos" className="enlace-modo">Cola del analista</Link>
            <Link to="/admin" className="enlace-modo">Administración</Link>
          </div>
        </div>
      </div>

      <main className="hoja">
        {apagado ? (
          <>
            {titulo}
            <div className="banda-campana">
              <div>
                <strong>El simulador está apagado</strong>
                <p className="small">
                  Levanta la API con <span className="id">BLINDAJE_DEMO=1</span>: sin esa bandera las rutas del simulador no existen.
                </p>
              </div>
            </div>
          </>
        ) : salud.isError ? (
          <>
            {titulo}
            <ErrorBloque error={salud.error} reintentar={() => salud.refetch()} />
          </>
        ) : (
          <div className="sim-rejilla">
            <Celular
              perfil={p}
              saldo={saldo}
              catalogo={catalogo.data}
              hora={formatoFecha(reloj).slice(11, 16)}
              movimientos={propios}
              pantalla={pantalla}
              irA={(x) => {
                setPantalla(x);
                if (x === "inicio") setErrorEnvio(null);
              }}
              form={form}
              setForm={setForm}
              respuesta={respuesta}
              huella={huella}
              enviando={enviando}
              error={errorEnvio}
              onEnviar={enviar}
              onHuella={onHuella}
            />
            {/* El título va con el panel: así el celular arranca arriba y cabe entero en la pantalla */}
            <div className="sim-columna">
              {titulo}
              <PanelEscenario
                perfil={p}
                saldo={saldo}
                cargandoPerfil={perfil.isLoading || salud.isLoading}
                errorPerfil={errorPerfil}
                usarCliente={abrirCliente}
                clienteAlAzar={clienteAlAzar}
                modo={modo}
                setModo={setModo}
                condiciones={condiciones}
                setCondicion={setCondicion}
                reloj={reloj}
                madrugada={esMadrugada(reloj)}
                setMadrugada={setMadrugada}
                escenario={escenario}
                generando={generando}
                errorEscenario={errorEscenario}
                generar={generar}
                descartarEscenario={descartarEscenario}
                ultimo={ultimo}
                reiniciar={reiniciar}
                reiniciando={reiniciando}
                avisoReinicio={avisoReinicio}
              />
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
