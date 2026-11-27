"""Agregar permisos de consulta y registro manual de asistencias."""

from alembic import op

revision = "8b76c125e904"
down_revision = "6a40d2c917be"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        INSERT INTO permiso (clave, descripcion)
        VALUES
            ('asistencia.ver', 'Consultar turnos asignados y asistencias del personal de la estancia'),
            ('asistencia.registrar', 'Registrar manualmente entradas y salidas de empleados de la estancia mediante PATCH /asistencias/{id}')
        ON CONFLICT (clave) DO NOTHING
    """)


def downgrade() -> None:
    op.execute("""
        DELETE FROM usuario_permiso
        WHERE permiso_id IN (
            SELECT id FROM permiso
            WHERE clave IN ('asistencia.ver', 'asistencia.registrar')
        )
    """)
    op.execute("""
        DELETE FROM permiso
        WHERE clave IN ('asistencia.ver', 'asistencia.registrar')
    """)
