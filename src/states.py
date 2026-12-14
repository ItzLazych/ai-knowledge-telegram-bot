from aiogram.fsm.state import State, StatesGroup


class ManagerRequestForm(StatesGroup):
    entering_contact = State()
    entering_question = State()


class UploadDocForm(StatesGroup):
    waiting_file = State()
