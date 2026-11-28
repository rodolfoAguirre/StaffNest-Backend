"""Agregar permiso para consultar tareas de asistencias."""

from alembic import op

revision = "c7e92a4051bd"
down_revision = "8b76c125e904"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        INSERT INTO permiso (clave, descripcion)
        VALUES ('asistencias_tasks.ver', 'Consultar tareas de asistencias de la estancia')
        ON CONFLICT (clave) DO NOTHING
    """)


def downgrade() -> None:
    op.execute("""
        DELETE FROM usuario_permiso
        WHERE permiso_id IN (SELECT id FROM permiso WHERE clave = 'asistencias_tasks.ver')
    """)
    op.execute("DELETE FROM permiso WHERE clave = 'asistencias_tasks.ver'")
