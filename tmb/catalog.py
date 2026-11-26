from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
from uuid import NAMESPACE_URL, uuid5


@dataclass(frozen=True)
class Tyrant:
    id: str
    name: str
    progress: int
    days: int


TYRANTS = [
    Tyrant('marrow', 'Марроу', 10, 12), Tyrant('duster', 'Дастер', 10, 13),
    Tyrant('goblin', 'Король гоблинов', 8, 12), Tyrant('drellen', 'Дреллен', 6, 10),
    Tyrant('mulmesh', 'Малмеш', 6, 9), Tyrant('gendricks', 'Гендрикс', 8, 10),
    Tyrant('nom', 'Ном', 6, 8),
]


@dataclass(frozen=True)
class Card:
    id: str
    name: str
    expansion: str
    front: Path
    back: Path
    audio: Path
    game_name: str | None = None

    def public(self):
        return {'id': self.id, 'name': self.name, 'game_name': self.game_name, 'expansion': self.expansion,
                'front': f'/media/{self.id}/front', 'back': f'/media/{self.id}/back',
                'audio': f'/media/{self.id}/audio'}


class Catalog:
    def __init__(self):
        self.cards: dict[str, Card] = {}
        self.tyrants = {t.id: t for t in TYRANTS}
        self.starting = {1: [], 2: [], 3: []}
        self.cooperative = []
        self.specials = []
        self.tyrant_cards = {t.id: [] for t in TYRANTS}

    @classmethod
    def load(cls, root: Path):
        catalog = cls()
        names = json.loads(Path(__file__).with_name('card_names.json').read_text(encoding='utf-8'))
        # Discover from any side so a removed front cannot hide an orphan set.
        fronts = set()
        for asset in root.rglob('*'):
            if not asset.is_file():
                continue
            for suffix in (' лицо.png', ' оборот.png', ' лицо.mp3'):
                if asset.name.endswith(suffix):
                    fronts.add(asset.with_name(asset.name.removesuffix(suffix) + ' лицо.png'))
                    break
        for front in sorted(fronts):
            stem = front.name.removesuffix(' лицо.png')
            relative = front.relative_to(root)
            expansion, category = relative.parts[:2]
            back = front.with_name(stem + ' оборот.png')
            audio = front.with_name(stem + ' лицо.mp3')
            missing = [path.name for path in (front, back, audio) if not path.is_file()]
            if missing:
                raise ValueError(f'Неполный комплект карты в Data: {relative}. Не найдены: {", ".join(missing)}')
            card_path = relative.with_name(stem).as_posix()
            card_id = uuid5(NAMESPACE_URL, card_path).hex
            card = Card(card_id, stem, expansion, front, back, audio, names.get(card_path))
            catalog.cards[card_id] = card
            if category == 'Кооперативные Встречи':
                catalog.cooperative.append(card_id)
            elif category == 'Роковые Встречи':
                matches = [t for t in TYRANTS if re.fullmatch(re.escape(t.name) + r'(?: \d+)?', stem)]
                if not matches:
                    raise ValueError(f'Неизвестный тиран: {relative}')
                catalog.tyrant_cards[matches[0].id].append(card_id)
            elif category == 'Особые Встречи':
                match = re.fullmatch(r'Особая (\d+)', stem)
                if not match:
                    raise ValueError(f'Неизвестная особая карта: {relative}')
                number = int(match[1])
                if expansion == 'База' and number <= 3:
                    catalog.starting[number].append(card_id)
                elif expansion == 'Эпоха Тирании' and 1 <= number <= 21:
                    catalog.starting[(number - 1) // 7 + 1].append(card_id)
                elif (expansion == 'База' and 4 <= number <= 6) or (expansion == '40 дней Дейлора' and number == 1):
                    catalog.specials.append(card_id)
        if any(not group for group in catalog.starting.values()) or len(catalog.cooperative) < 10:
            raise ValueError('В Data не хватает стартовых или кооперативных встреч.')
        return catalog

    def tyrants_public(self):
        return [asdict(t) for t in TYRANTS]
