from backend.main import accumulator, daily_prediction, load_settings


def generate_daily():
    return daily_prediction(load_settings())


def generate_accumulator():
    return accumulator(load_settings())
