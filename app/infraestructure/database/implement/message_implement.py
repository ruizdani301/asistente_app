from sqlalchemy.orm import sessionmaker
from app.infraestructure.database.repositories import ProcessMessageRepository
# from app.infraestructure.database.models import MessageORM  # Descomenta cuando tengas tu modelo


class MessageImplement(ProcessMessageRepository):
    def __init__(self, session_factory: sessionmaker):
        self.session_factory = session_factory

    def save_message(self, body: dict):
        # Abre una sesión nueva exclusiva para este guardado y la cierra al salir del 'with'
        with self.session_factory() as db:
            try:
                # Ejemplo de guardado con tu modelo ORM:
                # new_message = MessageORM(**body)
                # db.add(new_message)
                db.commit()
                # db.refresh(new_message)
                # return new_message
            except Exception as e:
                db.rollback()
                raise e
