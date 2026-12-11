from fastapi import APIRouter, Depends, Request, BackgroundTasks
import requests
from app.infraestructure.database.session import get_db
from sqlalchemy.orm import Session
from app.infraestructure.database.implement.message_implement import MessageImplement
from app.application.process_message_service import ProcessMessageService
import config
message = APIRouter(tags=["message"])

def register_message(db: Session = Depends(get_db)):
    repo = MessageImplement(db)
    return ProcessMessageService(repo)



@message.post("/webhook")
async def receive_message(request: Request,
                          background_tasks: BackgroundTasks,
                          messageservice: ProcessMessageService = Depends(register_message)):
    data = await request.json()
    # importar la clase de servicio con el metodo de servicio
    # procesar el mensaje recibido
    response = messageservice.process_message(data, background_tasks=background_tasks)
    return response
   