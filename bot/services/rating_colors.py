"""Five AQ rating bands shared by cards, standings and rating settlement."""
from bot.services.problem_random import DIFFICULTIES

COLORS={"check-in":"#3478d4","easy":"#12a4b4","medium":"#249c67","hard":"#e89b27","impossible":"#df4d66"}


def rating_hex(rating: int) -> str:
    level=next((key for key,band in DIFFICULTIES.items() if band.contains(rating)),"check-in" if rating<0 else "impossible")
    return COLORS[level]


def rating_rgb(rating: int) -> tuple[int,int,int]:
    value=rating_hex(rating).lstrip('#')
    return tuple(int(value[i:i+2],16) for i in (0,2,4))
