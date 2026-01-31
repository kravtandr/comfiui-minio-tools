"""
Утилиты для ComfyUI API Tools
"""
import os
import logging
from typing import Optional, List
from pathlib import Path

# Настройка логирования
logger = logging.getLogger(__name__)

# Константы для работы с изображениями
PIXEL_VALUE_MAX = 255.0
NORMALIZED_MIN = 0.0
NORMALIZED_MAX = 1.0
DEFAULT_IMAGE_QUALITY = 85
DEFAULT_VIDEO_CRF = 23
DEFAULT_FPS = 30
DEFAULT_GIF_DURATION = 100

# Константы для MinIO
DEFAULT_EXPIRES_HOURS_MIN = 1
DEFAULT_EXPIRES_HOURS_MAX = 168
DEFAULT_RETRY_ATTEMPTS = 5
DEFAULT_RETRY_DELAY = 1.0
DEFAULT_RETRY_BACKOFF = 2.0

# Поддерживаемые форматы
SUPPORTED_IMAGE_FORMATS = [".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"]
SUPPORTED_VIDEO_FORMATS = [".mp4", ".avi", ".mov", ".mkv", ".webm"]
SUPPORTED_GIF_FORMATS = [".gif"]

# Ограничения размера файлов (в байтах)
MAX_FILE_SIZE_IMAGE = 100 * 1024 * 1024  # 100 MB
MAX_FILE_SIZE_VIDEO = 500 * 1024 * 1024  # 500 MB
MAX_FILE_SIZE_GIF = 200 * 1024 * 1024  # 200 MB
MAX_FILE_SIZE_GENERAL = 500 * 1024 * 1024  # 500 MB

# Максимальные размеры изображений (в пикселях)
MAX_IMAGE_WIDTH = 10000
MAX_IMAGE_HEIGHT = 10000

# Таймауты операций (в секундах)
TIMEOUT_FILE_UPLOAD = 300  # 5 минут
TIMEOUT_FILE_DOWNLOAD = 300  # 5 минут
TIMEOUT_FFMPEG = 600  # 10 минут


def validate_file_path(file_path: str, allowed_dirs: Optional[List[str]] = None, 
                      allow_absolute: bool = True) -> str:
    """
    Валидация пути к файлу для предотвращения path traversal атак.
    
    Args:
        file_path: Путь к файлу для валидации
        allowed_dirs: Список разрешенных директорий (если None, проверка не выполняется)
        allow_absolute: Разрешить абсолютные пути
        
    Returns:
        Нормализованный абсолютный путь
        
    Raises:
        ValueError: Если путь невалиден или находится вне разрешенных директорий
    """
    if not file_path or not file_path.strip():
        raise ValueError("Путь к файлу не может быть пустым")
    
    # Нормализуем путь
    normalized = os.path.normpath(file_path.strip())
    
    # Проверка на попытки выхода за пределы (path traversal)
    if '..' in normalized.split(os.sep):
        raise ValueError(f"Путь содержит попытку выхода за пределы директории: {file_path}")
    
    # Если указаны разрешенные директории
    if allowed_dirs:
        abs_normalized = os.path.abspath(normalized)
        allowed_found = False
        
        for allowed_dir in allowed_dirs:
            abs_allowed = os.path.abspath(allowed_dir)
            # Проверяем, что нормализованный путь начинается с разрешенной директории
            try:
                Path(abs_normalized).relative_to(Path(abs_allowed))
                allowed_found = True
                break
            except ValueError:
                continue
        
        if not allowed_found:
            raise ValueError(
                f"Путь находится вне разрешенных директорий: {file_path}. "
                f"Разрешенные директории: {allowed_dirs}"
            )
        
        return abs_normalized
    
    # Если абсолютные пути не разрешены
    if not allow_absolute and os.path.isabs(normalized):
        raise ValueError(f"Абсолютные пути не разрешены: {file_path}")
    
    return os.path.abspath(normalized) if allow_absolute else normalized


def validate_expires_hours(hours: int) -> int:
    """
    Валидация времени жизни URL.
    
    Args:
        hours: Количество часов
        
    Returns:
        Валидированное значение
        
    Raises:
        ValueError: Если значение вне допустимого диапазона
    """
    if not isinstance(hours, int):
        raise TypeError(f"expires_hours должен быть целым числом, получен {type(hours)}")
    
    if not (DEFAULT_EXPIRES_HOURS_MIN <= hours <= DEFAULT_EXPIRES_HOURS_MAX):
        raise ValueError(
            f"expires_hours должен быть от {DEFAULT_EXPIRES_HOURS_MIN} до {DEFAULT_EXPIRES_HOURS_MAX}, "
            f"получено {hours}"
        )
    
    return hours


def validate_compression_quality(quality: int, min_val: int = 1, max_val: int = 100) -> int:
    """
    Валидация качества сжатия.
    
    Args:
        quality: Качество сжатия
        min_val: Минимальное значение
        max_val: Максимальное значение
        
    Returns:
        Валидированное значение
        
    Raises:
        ValueError: Если значение вне допустимого диапазона
    """
    if not isinstance(quality, int):
        raise TypeError(f"quality должен быть целым числом, получен {type(quality)}")
    
    if not (min_val <= quality <= max_val):
        raise ValueError(f"quality должен быть от {min_val} до {max_val}, получено {quality}")
    
    return quality


def validate_video_crf(crf: int, min_val: int = 0, max_val: int = 51) -> int:
    """
    Валидация CRF для видео.
    
    Args:
        crf: CRF значение
        min_val: Минимальное значение
        max_val: Максимальное значение
        
    Returns:
        Валидированное значение
        
    Raises:
        ValueError: Если значение вне допустимого диапазона
    """
    if not isinstance(crf, int):
        raise TypeError(f"crf должен быть целым числом, получен {type(crf)}")
    
    if not (min_val <= crf <= max_val):
        raise ValueError(f"crf должен быть от {min_val} до {max_val}, получено {crf}")
    
    return crf


def check_ffmpeg_available() -> bool:
    """
    Проверяет доступность FFmpeg в системе.
    
    Returns:
        True если FFmpeg доступен, False иначе
    """
    try:
        import subprocess
        result = subprocess.run(
            ["ffmpeg", "-version"],
            capture_output=True,
            text=True,
            timeout=5
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired, Exception):
        return False


def validate_file_size(file_path: str, max_size: int) -> None:
    """
    Проверяет размер файла.
    
    Args:
        file_path: Путь к файлу
        max_size: Максимальный размер в байтах
        
    Raises:
        ValueError: Если файл слишком большой
        FileNotFoundError: Если файл не найден
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Файл не найден: {file_path}")
    
    file_size = os.path.getsize(file_path)
    if file_size > max_size:
        size_mb = file_size / (1024 * 1024)
        max_mb = max_size / (1024 * 1024)
        raise ValueError(
            f"Файл слишком большой: {size_mb:.2f} MB. "
            f"Максимальный размер: {max_mb:.2f} MB"
        )


def validate_image_dimensions(image_array) -> None:
    """
    Проверяет размеры изображения.
    
    Args:
        image_array: Массив изображения (numpy array)
        
    Raises:
        ValueError: Если изображение слишком большое
    """
    import numpy as np
    
    if not isinstance(image_array, np.ndarray):
        raise TypeError("image_array должен быть numpy array")
    
    if len(image_array.shape) < 2:
        raise ValueError("Некорректный формат изображения")
    
    height, width = image_array.shape[:2]
    
    if height > MAX_IMAGE_HEIGHT or width > MAX_IMAGE_WIDTH:
        raise ValueError(
            f"Изображение слишком большое: {width}x{height} пикселей. "
            f"Максимум: {MAX_IMAGE_WIDTH}x{MAX_IMAGE_HEIGHT} пикселей"
        )


def validate_stream_size(stream, max_size: int) -> None:
    """
    Проверяет размер потока данных.
    
    Args:
        stream: Поток данных (BytesIO)
        max_size: Максимальный размер в байтах
        
    Raises:
        ValueError: Если поток слишком большой
    """
    from io import BytesIO
    
    if not isinstance(stream, BytesIO):
        raise TypeError("stream должен быть BytesIO")
    
    current_pos = stream.tell()
    stream.seek(0, 2)  # Переходим в конец
    size = stream.tell()
    stream.seek(current_pos)  # Возвращаемся на исходную позицию
    
    if size > max_size:
        size_mb = size / (1024 * 1024)
        max_mb = max_size / (1024 * 1024)
        raise ValueError(
            f"Поток данных слишком большой: {size_mb:.2f} MB. "
            f"Максимальный размер: {max_mb:.2f} MB"
        )

