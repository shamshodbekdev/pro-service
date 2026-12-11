from aiogram.fsm.state import State, StatesGroup


class Registration(StatesGroup):
    name = State()
    phone = State()


class Search(StatesGroup):
    query = State()


class Promo(StatesGroup):
    code = State()


class FindOrder(StatesGroup):
    order_id = State()


class WriteReview(StatesGroup):
    text = State()


class SupportChat(StatesGroup):
    message = State()


class AdminReply(StatesGroup):
    text = State()


class ReceiptUpload(StatesGroup):
    file = State()


class ReviewReason(StatesGroup):
    text = State()


class ManualDelivery(StatesGroup):
    text = State()


class HumoAttach(StatesGroup):
    order_ref = State()  # admin types the order id an unmatched transfer belongs to
