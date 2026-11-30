from temporalio import workflow
from datetime import timedelta
from temporalio.common import RetryPolicy


@workflow.defn
class ReconWorkflow:
    @workflow.run
    async def run(self, dominio_data: str) -> dict:
        # Punto 1.2: se referencia la actividad por NOMBRE (string), no se
        # importa la función real — evita arrastrar al sandbox del workflow
        # las dependencias pesadas (SQLAlchemy, langgraph, etc.) que importa
        # temp_workflows/activity.py. También se elimina uuid.uuid4() del
        # activity_id (rompía el determinismo del replay) y los parámetros
        # redundantes (versioning_intent, task_queue ya heredado del worker).
        return await workflow.execute_activity(
            "sample_activity",
            dominio_data,
            start_to_close_timeout=timedelta(hours=1),
            heartbeat_timeout=timedelta(seconds=60),
            retry_policy=RetryPolicy(
                maximum_attempts=3,
                non_retryable_error_types=["ValueError"],
            ),
        )
