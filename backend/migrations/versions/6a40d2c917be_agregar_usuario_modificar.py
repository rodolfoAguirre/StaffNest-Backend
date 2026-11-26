"""Agregar el permiso usuario.modificar al catálogo."""

from alembic import op

revision = "6a40d2c917be"
down_revision = "0fa5efcc77e0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        INSERT INTO permiso (clave, descripcion)
        VALUES (
            'usuario.modificar',
            'Modificar nombre, apellido, tipo de personal, estatus, sala y turno predeterminado de empleados y asistentes de la estancia'
        )
        ON CONFLICT (clave) DO NOTHING
    """)


def downgrade() -> None:
    op.execute("""
        DELETE FROM usuario_permiso
        WHERE permiso_id IN (
            SELECT id FROM permiso WHERE clave = 'usuario.modificar'
        )
    """)
    op.execute("DELETE FROM permiso WHERE clave = 'usuario.modificar'")
