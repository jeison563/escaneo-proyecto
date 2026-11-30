import logging
import os
import subprocess
from pathlib import Path
import typer

# Punto 9.9: la CLI corre en la máquina del desarrollador, fuera de cualquier
# contenedor. Ya NO importa core.config (que exige todas las variables de
# entorno de producción y hace mkdir en /downloads) — resuelve su propia
# configuración mínima.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

DEV_COMPOSE = Path(os.getenv("DEV_COMPOSE_PATH", "docker-compose.dev.yml"))

app = typer.Typer()


def docker_commands(*args, mode=None):
    try:
        if mode == "test":
            if not DEV_COMPOSE.exists():
                typer.echo(f"No se encontró {DEV_COMPOSE}")
                raise typer.Exit(code=1)
            subprocess.run(
                ["docker", "compose", "-f", str(DEV_COMPOSE), *args],
                check=True,
            )
        else:
            subprocess.run(["docker", "compose", *args], check=True)

    except FileNotFoundError:
        typer.echo("Docker no está instalado o no está en el PATH")
        raise typer.Exit(code=127)

    except KeyboardInterrupt:
        typer.echo("Interrumpido por el usuario")
        raise typer.Exit(code=130)

    except subprocess.CalledProcessError as e:
        code = e.returncode
        if code < 0:
            code = 128 + abs(code)
        code = min(code, 255)
        typer.echo(f"docker terminó con error (código {code})")
        raise typer.Exit(code=code)


_DEV_OPT = typer.Option(False, "--dev", help="Usar docker-compose.dev.yml")


@app.command()
def local_up():
    docker_commands("up", "-d", "--build", mode="test")


@app.command()
def up():
    docker_commands("up", "-d", "--build")


# Punto 1.10: TODOS los comandos ahora aceptan --dev, no solo local_up.
@app.command()
def down(dev: bool = _DEV_OPT):
    docker_commands("down", mode="test" if dev else None)


@app.command()
def stop(dev: bool = _DEV_OPT):
    docker_commands("stop", mode="test" if dev else None)


@app.command()
def start(dev: bool = _DEV_OPT):
    docker_commands("start", mode="test" if dev else None)


@app.command()
def logs(dev: bool = _DEV_OPT):
    docker_commands("logs", "-f", mode="test" if dev else None)


if __name__ == "__main__":
    app()
