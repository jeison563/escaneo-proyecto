"""
Helper centralizado para ejecutar subprocesos (amass, nmap, nuclei) de forma
consistente: mata el proceso completo (su grupo) ante timeout o cancelación,
una sola vez, sin doble-kill ni procesos huérfanos.
"""
import asyncio
import contextlib
import os
import signal


async def run_cmd(*args: str, timeout: float):
    """Ejecuta un comando en su propio grupo de proceso (start_new_session=True)
    y garantiza que se mate POR COMPLETO ante timeout o cancelación de la tarea.

    Devuelve (returncode, stdout_bytes, stderr_bytes).
    Lanza asyncio.TimeoutError si se excede `timeout`.
    Relanza asyncio.CancelledError si la tarea fue cancelada.
    """
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,  # nuevo process group -> se puede matar de forma atómica
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        return proc.returncode, out, err
    except (asyncio.TimeoutError, asyncio.CancelledError):
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
        await proc.wait()
        raise
