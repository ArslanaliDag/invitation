import re
import argparse
from statistics import median
from pathlib import Path, PureWindowsPath
from PIL import Image, ImageColor, ImageDraw, ImageFont


def read_settings(env_file):
    settings = {}
    for line_number, line in enumerate(env_file.read_text(encoding='utf-8-sig').splitlines(), 1):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        key, separator, value = line.partition('=')
        if not separator or not key.strip():
            raise ValueError(f'строка {line_number} должна иметь формат ИМЯ=значение')
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        settings[key.strip()] = value
    return settings


def find_name_line(grayscale):
    """Найти контрастную горизонтальную линию в центральной части шаблона."""
    width, height = grayscale.size
    pixels = grayscale.load()
    sample_columns = range(width // 4, max(width // 4 + 1, 3 * width // 4), max(1, width // 80))
    background_offset = 12
    candidates = []

    for y in range(max(height // 5, background_offset), min(4 * height // 5, height - background_offset)):
        brighter = []
        darker = []
        for x in sample_columns:
            current = pixels[x, y]
            above = pixels[x, y - background_offset]
            below = pixels[x, y + background_offset]
            if current >= max(above, below) + 20:
                brighter.append(current - max(above, below))
            elif current <= min(above, below) - 20:
                darker.append(min(above, below) - current)

        # У линии контраст сохраняется почти по всей ширине, включая фон
        # по обе стороны от неё. Обычная строка текста содержит пробелы.
        for contrasts in (brighter, darker):
            if len(contrasts) >= 0.9 * len(sample_columns):
                candidates.append((y, median(contrasts)))

    if not candidates or candidates[-1][0] - candidates[0][0] > background_offset:
        return None

    return max(candidates, key=lambda candidate: candidate[1])[0]


def main():
    parser = argparse.ArgumentParser(description='Генерация именных приглашений.')
    parser.add_argument('image', nargs='?', help='Путь к шаблону или имя файла из папки шаблонов')
    parser.add_argument(
        '--text-y', type=int,
        help='Вертикальная координата ФИО после масштабирования, если в шаблоне нет линии',
    )
    args = parser.parse_args()

    env_file = Path(__file__).resolve().with_name('.env')
    try:
        settings = read_settings(env_file)
        resolution = int(settings['DPI'])
        width_px = int(float(settings['WIDTH_MM']) / 25.4 * resolution)
        height_px = int(float(settings['HEIGHT_MM']) / 25.4 * resolution)
        font_size = int(settings['FONT_SIZE'])
        name_offset_above_line = int(settings['TEXT_OFFSET_ABOVE_LINE'])
        light_background_color = ImageColor.getcolor(settings['TEXT_COLOR_LIGHT_BACKGROUND'], 'RGB')
        dark_background_color = ImageColor.getcolor(settings['TEXT_COLOR_DARK_BACKGROUND'], 'RGB')
        text_y = settings.get('TEXT_Y', '')
        text_y_position = args.text_y if args.text_y is not None else (int(text_y) if text_y else None)
        if min(resolution, width_px, height_px, font_size) <= 0:
            raise ValueError('размеры изображения, DPI и FONT_SIZE должны быть положительными')
        if name_offset_above_line < 0:
            raise ValueError('TEXT_OFFSET_ABOVE_LINE должен быть неотрицательным')
        default_image_path = env_file.parent / settings['IMAGE_FILE']
        image_path = Path(args.image) if args.image else default_image_path
        if args.image and image_path.parent == Path('.') and not image_path.is_file():
            image_path = default_image_path.parent / image_path
        font_path = env_file.parent / settings['FONT_FILE']
        output = env_file.parent / settings['OUTPUT_DIR']
        invitation_text = settings.get('INVITATION_TEXT', '')
        if invitation_text:
            names = [invitation_text]
        else:
            names_path = env_file.parent / settings['NAMES_FILE']
            names = names_path.read_text(encoding='utf-8').splitlines()
    except KeyError as error:
        parser.error(f'В .env отсутствует параметр {error.args[0]}.')
    except (OSError, ValueError, OverflowError) as error:
        parser.error(f'Ошибка загрузки настроек из .env: {error}')

    with Image.open(image_path) as source:
        image = source.resize((width_px, height_px)).convert('RGB')
    grayscale = image.convert('L')

    if text_y_position is None:
        line_y = find_name_line(grayscale)
        if line_y is None:
            parser.error('Не удалось однозначно определить линию для ФИО. Задайте TEXT_Y в .env.')
        text_y_position = line_y - name_offset_above_line
    if not 0 <= text_y_position < height_px:
        parser.error(f'Координата ФИО должна быть от 0 до {height_px - 1}.')

    background_y = min(text_y_position + font_size // 2, height_px - 1)
    background = grayscale.getpixel((width_px // 2, background_y))
    text_color = dark_background_color if background < 128 else light_background_color
    font = ImageFont.truetype(str(font_path), font_size)
    output.mkdir(parents=True, exist_ok=True)

    for name in names:
        img_copy = image.copy()
        draw = ImageDraw.Draw(img_copy)
        left, _, right, _ = draw.textbbox((0, 0), name, font=font)
        text_x_position = (width_px - (right - left)) // 2
        draw.text((text_x_position, text_y_position), name, fill=text_color, font=font)

        file_name = name.replace(' ', '_').replace('ь', '').replace('ё', 'е')
        file_name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', file_name)
        if PureWindowsPath(f'{file_name}.jpeg').is_reserved():
            file_name = f'_{file_name}'
        img_copy.save(output / f'{file_name}.jpeg')

    print(f'Готово! Все изображения сохранены в папке {output}.')


if __name__ == '__main__':
    main()
