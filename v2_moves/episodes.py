"""Change the order and timing here without editing either character."""
from dataclasses import dataclass

from moves import Track
import dad2
import son2


@dataclass(frozen=True)
class Episode:
    father: Track
    son: Track
    lines: tuple
    lights: tuple
    father_expression: str | None = None
    son_expression: str | None = None


EPISODES = (
    Episode(
        Track(dad2.MOVES, [(0, 'idle'), (.28, 'scold'), (1.5, 'tap'),
                           (2.88, 'disco'), (4.9, 'robot'), (6.25, 'wink')]),
        Track(son2.MOVES, [(0, 'nod'), (.54, 'hide'), (1.54, 'glance'),
                           (2.94, 'shock'), (4.32, 'laugh'), (6.6, 'nod')]),
        ((0, 1.65, 'DAD', 'NO MUSIC AFTER TEN.'),
         (1.68, 3.18, 'SON', 'WHY’S YOUR FOOT TAPPING?'),
         (5.6, 7.95, 'DAD', "IT’S A REFLEX!")),
        ((3, 7.9),),
    ),
    Episode(
        Track(dad2.MOVES, [(0, 'disco'), (1.38, 'freeze'), (2.31, 'scold'),
                           (2.9, 'wink'), (4.1, 'robot'), (5.94, 'disco'), (7.36, 'freeze')]),
        Track(son2.MOVES, [(0, 'glance'), (.4, 'film'), (1.55, 'freeze'),
                           (2.25, 'hide'), (3, 'shock'), (4.05, 'film'), (6.66, 'laugh')]),
        ((0, 1.49, 'SON', 'GOT THAT ON VIDEO!'),
         (1.52, 2.98, 'DAD', 'DELETE IT.'),
         (3, 4.2, 'DAD', 'WAIT…'),
         (4.24, 6.4, 'DAD', 'GET MY GOOD SIDE.')),
        ((0, 1.54), (3.95, 8)),
    ),
)
