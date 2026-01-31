import os
from minio import Minio
import mimetypes
from datetime import timedelta
import imageio
import numpy as np
from PIL import Image
from io import BytesIO
import tempfile
import subprocess
import time
import threading
from typing import Optional, List, Callable, Any, Tuple
from urllib3.exceptions import ResponseError, MaxRetryError
from minio.error import S3Error

from .utils import (
    logger,
    PIXEL_VALUE_MAX,
    NORMALIZED_MAX,
    DEFAULT_RETRY_ATTEMPTS,
    DEFAULT_RETRY_DELAY,
    DEFAULT_RETRY_BACKOFF,
    check_ffmpeg_available,
    TIMEOUT_FFMPEG
)

class MinioHandler:
    """
    Обработчик для работы с MinIO хранилищем.
    
    Поддерживает загрузку и скачивание файлов, работу с изображениями, видео и GIF,
    сжатие медиа-файлов, повторные попытки при ошибках соединения.
    """
    
    _instance: Optional['MinioHandler'] = None
    _lock = threading.Lock()
    
    def __init__(self):
        """
        Инициализация MinioHandler.
        
        Получает параметры подключения из переменных окружения и создает клиент MinIO.
        """
        # Получаем endpoint (должен быть в формате "host:port")
        self.minio_endpoint = os.getenv("MINIO_ENDPOINT")
        
        # Проверяем и исправляем порт, если используется порт веб-интерфейса (9003) вместо API порта (9002)
        if self.minio_endpoint and ":9003" in self.minio_endpoint:
            logger.warning(
                "Обнаружен порт 9003 (веб-интерфейс) в endpoint. Для API нужен порт 9002! "
                f"Автоматически исправляю endpoint: {self.minio_endpoint} -> "
                f"{self.minio_endpoint.replace(':9003', ':9002')}"
            )
            self.minio_endpoint = self.minio_endpoint.replace(':9003', ':9002')
            # Обновляем переменную окружения для последующего использования
            os.environ["MINIO_ENDPOINT"] = self.minio_endpoint
        
        # Получаем credentials согласно документации:
        # Access Key: MINIO_ROOT_USER или MINIO_ACCESS_KEY, по умолчанию "minioadmin"
        self.minio_access_key = os.getenv("MINIO_ROOT_USER") or os.getenv("MINIO_ACCESS_KEY") or "minioadmin"
        
        # Secret Key: MINIO_ROOT_PASSWORD или MINIO_SECRET_KEY
        self.minio_secret_key = os.getenv("MINIO_ROOT_PASSWORD") or os.getenv("MINIO_SECRET_KEY")
        
        # Secure: по умолчанию False (HTTP)
        self.minio_secure = os.getenv("MINIO_SECURE", "false").lower() == "true"
        
        # Настройки для повторных попыток
        self.max_retries = int(os.getenv("MINIO_MAX_RETRIES", str(DEFAULT_RETRY_ATTEMPTS)))
        self.retry_delay = float(os.getenv("MINIO_RETRY_DELAY", str(DEFAULT_RETRY_DELAY)))
        self.retry_backoff = float(os.getenv("MINIO_RETRY_BACKOFF", str(DEFAULT_RETRY_BACKOFF)))
        
        # Проверка доступности FFmpeg
        self._ffmpeg_available = check_ffmpeg_available()
        if not self._ffmpeg_available:
            logger.warning("FFmpeg не найден. Сжатие видео будет недоступно.")
        
        self.client = None
        self.last_error: Optional[str] = None
        self.initialize_minio_client()
    
    @classmethod
    def get_instance(cls) -> 'MinioHandler':
        """
        Получить singleton экземпляр MinioHandler.
        
        Returns:
            Экземпляр MinioHandler
        """
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance
    
    @classmethod
    def reset_instance(cls) -> None:
        """
        Сбросить singleton экземпляр (для тестирования).
        """
        with cls._lock:
            cls._instance = None
    
    def _retry_on_error(self, func: Callable, *args, **kwargs) -> Any:
        """
        Выполняет функцию с повторными попытками при ошибках соединения.
        Использует экспоненциальную задержку между попытками.
        
        Args:
            func: Функция для выполнения
            *args: Позиционные аргументы для функции
            **kwargs: Именованные аргументы для функции
            
        Returns:
            Результат выполнения функции
            
        Raises:
            Последнее исключение, если все попытки исчерпаны
        """
        last_exception = None
        
        for attempt in range(self.max_retries):
            try:
                return func(*args, **kwargs)
            except (ResponseError, MaxRetryError, ConnectionError, OSError) as e:
                # Эти ошибки всегда требуют повторной попытки
                last_exception = e
                error_str = str(e)
                
                if attempt < self.max_retries - 1:
                    # Вычисляем задержку с экспоненциальным увеличением
                    delay = self.retry_delay * (self.retry_backoff ** attempt)
                    logger.warning(
                        f"Ошибка при выполнении операции (попытка {attempt + 1}/{self.max_retries}): {error_str}. "
                        f"Повторная попытка через {delay:.2f} секунд..."
                    )
                    time.sleep(delay)
                else:
                    # Последняя попытка не удалась
                    logger.error(f"Все {self.max_retries} попыток исчерпаны. Последняя ошибка: {error_str}")
            
            except S3Error as e:
                # Для S3Error проверяем код ошибки
                last_exception = e
                error_str = str(e)
                error_code = getattr(e, 'code', '')
                
                # Ошибки, которые требуют повторной попытки (временные ошибки сервера)
                retryable_codes = ['ServiceUnavailable', 'InternalError', 'SlowDown', 'RequestTimeout']
                retryable_status_codes = ['503', '500', '502', '504']
                
                # Проверяем код ошибки и текст ошибки
                is_retryable = (
                    error_code in retryable_codes or
                    any(code in error_str for code in retryable_status_codes) or
                    "too many" in error_str.lower() or
                    "connection" in error_str.lower() or
                    "timeout" in error_str.lower()
                )
                
                if not is_retryable:
                    # Если ошибка не подлежит повторной попытке, сразу выбрасываем
                    raise
                
                if attempt < self.max_retries - 1:
                    # Вычисляем задержку с экспоненциальным увеличением
                    delay = self.retry_delay * (self.retry_backoff ** attempt)
                    logger.warning(
                        f"Ошибка MinIO (код: {error_code}) при выполнении операции "
                        f"(попытка {attempt + 1}/{self.max_retries}): {error_str}. "
                        f"Повторная попытка через {delay:.2f} секунд..."
                    )
                    time.sleep(delay)
                else:
                    # Последняя попытка не удалась
                    logger.error(
                        f"Все {self.max_retries} попыток исчерпаны. "
                        f"Последняя ошибка (код: {error_code}): {error_str}"
                    )
            
            except Exception as e:
                # Для других исключений проверяем текст ошибки
                last_exception = e
                error_str = str(e)
                
                # Проверяем, является ли это временной ошибкой
                is_retryable = (
                    "503" in error_str or
                    "500" in error_str or
                    "502" in error_str or
                    "504" in error_str or
                    "too many" in error_str.lower() or
                    "connection" in error_str.lower() or
                    "timeout" in error_str.lower()
                )
                
                if not is_retryable:
                    # Если ошибка не подлежит повторной попытке, сразу выбрасываем
                    raise
                
                if attempt < self.max_retries - 1:
                    # Вычисляем задержку с экспоненциальным увеличением
                    delay = self.retry_delay * (self.retry_backoff ** attempt)
                    logger.warning(
                        f"Ошибка при выполнении операции (попытка {attempt + 1}/{self.max_retries}): {error_str}. "
                        f"Повторная попытка через {delay:.2f} секунд..."
                    )
                    time.sleep(delay)
                else:
                    # Последняя попытка не удалась
                    logger.error(f"Все {self.max_retries} попыток исчерпаны. Последняя ошибка: {error_str}")
        
        # Если все попытки исчерпаны, выбрасываем последнее исключение
        raise last_exception

    def initialize_minio_client(self) -> None:
        """
        Инициализация клиента Minio с проверкой параметров.
        
        Raises:
            ValueError: Если отсутствуют обязательные параметры подключения
            Exception: Если не удалось создать клиент
        """
        if not self.minio_endpoint:
            error_msg = "MINIO_ENDPOINT не установлен. Проверьте конфигурацию."
            logger.error(error_msg)
            self.last_error = error_msg
            raise ValueError(error_msg)
        
        if not self.minio_access_key:
            error_msg = "MINIO_ACCESS_KEY или MINIO_ROOT_USER не установлен. Проверьте конфигурацию."
            logger.error(error_msg)
            self.last_error = error_msg
            raise ValueError(error_msg)
        
        if not self.minio_secret_key:
            error_msg = "MINIO_SECRET_KEY или MINIO_ROOT_PASSWORD не установлен. Проверьте конфигурацию."
            logger.error(error_msg)
            self.last_error = error_msg
            raise ValueError(error_msg)
        
        try:
            self.client = Minio(
                self.minio_endpoint,
                access_key=self.minio_access_key,
                secret_key=self.minio_secret_key,
                secure=self.minio_secure,
            )
            logger.info(f"Клиент инициализирован: endpoint={self.minio_endpoint}, secure={self.minio_secure}")
        except Exception as e:
            error_msg = f"Ошибка инициализации клиента Minio: {str(e)}"
            logger.error(error_msg, exc_info=True)
            self.last_error = error_msg
            raise

    def is_minio_connected(self, bucket_name: str) -> bool:
        """
        Проверка подключения к Minio и существования bucket.
        
        Если bucket не существует, пытается создать его автоматически.
        
        Args:
            bucket_name: Имя bucket для проверки
            
        Returns:
            True если подключение успешно и bucket существует/создан, False иначе
        """
        if self.client is None:
            error_msg = "Клиент Minio не инициализирован"
            logger.error(error_msg)
            self.last_error = error_msg
            return False
        
        try:
            # Проверяем существование bucket с повторными попытками
            def check_bucket():
                return self.client.bucket_exists(bucket_name)
            
            exists = self._retry_on_error(check_bucket)
            
            if not exists:
                # Пытаемся создать bucket, если его нет
                try:
                    logger.info(f"Bucket '{bucket_name}' не существует. Попытка создать...")
                    def create_bucket():
                        self.client.make_bucket(bucket_name)
                    self._retry_on_error(create_bucket)
                    logger.info(f"Bucket '{bucket_name}' успешно создан")
                    return True
                except Exception as create_error:
                    error_msg = f"Не удалось создать bucket '{bucket_name}': {str(create_error)}"
                    logger.error(error_msg, exc_info=True)
                    self.last_error = error_msg
                    return False
            return True
        except Exception as e:
            error_msg = f"Ошибка подключения к Minio (bucket: {bucket_name}): {str(e)}"
            logger.error(error_msg, exc_info=True)
            self.last_error = error_msg
            return False
    
    def get_last_error(self) -> Optional[str]:
        """
        Получить последнюю ошибку.
        
        Returns:
            Текст последней ошибки или None, если ошибок не было
        """
        return self.last_error

    def put_file(self, bucket_name: str, file_name: str, file_stream: BytesIO, 
                 length: int, content_type: str = "application/octet-stream") -> Any:
        """
        Загружает файл в MinIO.
        
        Args:
            bucket_name: Имя bucket
            file_name: Имя файла в bucket
            file_stream: Поток данных файла
            length: Размер файла в байтах
            content_type: MIME-тип файла
            
        Returns:
            Результат операции загрузки
            
        Raises:
            RuntimeError: Если клиент не инициализирован
        """
        if self.client is None:
            raise RuntimeError("Клиент Minio не инициализирован")
        
        def upload():
            file_stream.seek(0)  # Сбрасываем позицию перед каждой попыткой
            return self.client.put_object(
                bucket_name=bucket_name, object_name=file_name, data=file_stream, length=length, content_type=content_type
            )
        
        return self._retry_on_error(upload)

    def put_image_by_stream(self, bucket_name: str, file_name: str, file_stream: BytesIO) -> Any:
        """
        Загружает изображение в MinIO из потока.
        
        Args:
            bucket_name: Имя bucket
            file_name: Имя файла в bucket
            file_stream: Поток данных изображения
            
        Returns:
            Результат операции загрузки
        """
        file_extension = os.path.splitext(file_name)[-1]
        file_stream_size = file_stream.getbuffer().nbytes
        file_extension = file_extension.split(".")[-1]
        content_type = mimetypes.types_map.get(
            "." + file_extension.lower(), "application/octet-stream"
        )
        return self.put_file(
            bucket_name=bucket_name,
            file_name=file_name,
            file_stream=file_stream,
            length=file_stream_size,
            content_type=content_type,
        )

    def put_media_by_stream(self, bucket_name: str, file_name: str, file_stream: BytesIO, 
                           media_type: str = "image") -> Any:
        """
        Универсальный метод для загрузки медиа-файлов.
        
        Args:
            bucket_name: Имя bucket
            file_name: Имя файла в bucket
            file_stream: Поток данных медиа-файла
            media_type: Тип медиа ("image", "video", "gif")
            
        Returns:
            Результат операции загрузки
        """
        file_stream_size = file_stream.getbuffer().nbytes
        file_extension = os.path.splitext(file_name)[-1].lower()
        
        # Определяем MIME-тип
        content_type = mimetypes.types_map.get(file_extension, "application/octet-stream")
        
        # Для специфических типов медиа устанавливаем правильный MIME-тип
        if media_type == "video":
            video_types = {
                ".mp4": "video/mp4",
                ".avi": "video/x-msvideo",
                ".mov": "video/quicktime",
                ".mkv": "video/x-matroska",
                ".webm": "video/webm",
            }
            content_type = video_types.get(file_extension, mimetypes.types_map.get(file_extension, "video/mp4"))
        elif media_type == "gif" and file_extension == ".gif":
            content_type = "image/gif"
        elif media_type == "image" and file_extension in [".png", ".jpg", ".jpeg", ".webp"]:
            content_type = mimetypes.types_map.get(file_extension, "image/png")
        
        return self.put_file(
            bucket_name=bucket_name,
            file_name=file_name,
            file_stream=file_stream,
            length=file_stream_size,
            content_type=content_type,
        )

    def compress_image(self, image_array: np.ndarray, format: str = "png", 
                      quality: int = 85, optimize: bool = True) -> BytesIO:
        """
        Сжатие изображения.
        
        Args:
            image_array: Массив numpy с изображением
            format: Формат выходного изображения ("png", "jpg", "jpeg", "webp")
            quality: Качество сжатия (1-100, только для JPEG/WebP)
            optimize: Включить оптимизацию
            
        Returns:
            BytesIO поток с сжатым изображением
        """
        # Конвертируем numpy array в PIL Image
        if image_array.dtype != np.uint8:
            image_array = (image_array * PIXEL_VALUE_MAX).astype(np.uint8)
        
        image = Image.fromarray(image_array)
        
        # Создаем BytesIO для результата
        output = BytesIO()
        
        if format.lower() == "png":
            image.save(output, format="PNG", optimize=optimize, compress_level=6)
        elif format.lower() in ["jpg", "jpeg"]:
            # Конвертируем в RGB если нужно
            if image.mode in ("RGBA", "LA", "P"):
                image = image.convert("RGB")
            image.save(output, format="JPEG", quality=quality, optimize=optimize)
        elif format.lower() == "webp":
            image.save(output, format="WebP", quality=quality, optimize=optimize)
        else:
            image.save(output, format="PNG", optimize=optimize)
        
        output.seek(0)
        return output

    def compress_video(self, frames: List[np.ndarray], crf: int = 23, fps: int = 30) -> Optional[BytesIO]:
        """
        Сжатие видео с помощью FFmpeg.
        
        Args:
            frames: Список кадров видео (numpy arrays)
            crf: CRF значение для сжатия (0-51, меньше = лучше качество)
            fps: Количество кадров в секунду
            
        Returns:
            BytesIO поток с сжатым видео или None, если FFmpeg недоступен
            
        Raises:
            RuntimeError: Если FFmpeg не установлен
        """
        if not frames:
            return None
        
        if not self._ffmpeg_available:
            raise RuntimeError(
                "FFmpeg не найден. Установите FFmpeg для сжатия видео. "
                "На Ubuntu/Debian: sudo apt-get install ffmpeg"
            )
            
        # Создаем временную папку для работы с видео
        with tempfile.TemporaryDirectory() as temp_dir:
            # Сохраняем кадры как временные изображения
            frame_files = []
            for i, frame in enumerate(frames):
                frame_file = os.path.join(temp_dir, f"frame_{i:06d}.png")
                if frame.dtype != np.uint8:
                    frame = (frame * 255).astype(np.uint8)
                Image.fromarray(frame).save(frame_file)
                frame_files.append(frame_file)
            
            # Путь к выходному видео
            output_video = os.path.join(temp_dir, "output.mp4")
            
            # Команда FFmpeg для создания видео
            cmd = [
                "ffmpeg", "-y",  # -y для перезаписи файла
                "-framerate", str(fps),
                "-i", os.path.join(temp_dir, "frame_%06d.png"),
                "-c:v", "libx264",
                "-crf", str(crf),
                "-pix_fmt", "yuv420p",
                output_video
            ]
            
            try:
                # Запускаем FFmpeg с таймаутом
                result = subprocess.run(
                    cmd, 
                    capture_output=True, 
                    text=True, 
                    check=True,
                    timeout=TIMEOUT_FFMPEG
                )
                logger.debug(f"FFmpeg выполнен успешно: {result.stdout}")
                
                # Читаем сжатое видео в BytesIO
                with open(output_video, "rb") as f:
                    video_data = BytesIO(f.read())
                
                return video_data
                
            except subprocess.TimeoutExpired:
                logger.error(f"FFmpeg превысил таймаут {TIMEOUT_FFMPEG} секунд")
                raise RuntimeError(f"FFmpeg превысил таймаут {TIMEOUT_FFMPEG} секунд")
            except subprocess.CalledProcessError as e:
                logger.error(f"Ошибка FFmpeg: {e.stderr}", exc_info=True)
                raise RuntimeError(f"Ошибка при сжатии видео: {e.stderr}")
            except FileNotFoundError:
                logger.error("FFmpeg не найден")
                raise RuntimeError("FFmpeg не найден. Установите FFmpeg для сжатия видео.")

    def compress_gif(self, frames: List[np.ndarray], optimize: bool = True, 
                    duration: int = 100) -> Optional[BytesIO]:
        """
        Сжатие GIF.
        
        Args:
            frames: Список кадров GIF (numpy arrays)
            optimize: Включить оптимизацию GIF
            duration: Длительность каждого кадра в миллисекундах
            
        Returns:
            BytesIO поток с сжатым GIF или None, если frames пуст
        """
        if not frames:
            return None
            
        # Конвертируем кадры в PIL Images
        pil_frames = []
        for frame in frames:
            if frame.dtype != np.uint8:
                frame = (frame * PIXEL_VALUE_MAX).astype(np.uint8)
            pil_frames.append(Image.fromarray(frame))
        
        # Создаем BytesIO для результата
        output = BytesIO()
        
        # Сохраняем как GIF
        pil_frames[0].save(
            output,
            format="GIF",
            save_all=True,
            append_images=pil_frames[1:],
            duration=duration,
            loop=0,
            optimize=optimize
        )
        
        output.seek(0)
        return output

    def get_all_files_in_bucket(self, bucket_name: str, media_type: str = "all") -> List[str]:
        """
        Получение списка файлов в bucket с фильтрацией по типу.
        
        Args:
            bucket_name: Имя bucket
            media_type: Тип медиа для фильтрации ("all", "image", "video", "gif")
            
        Returns:
            Список имен файлов
        """
        files = []
        
        def list_objects():
            return list(self.client.list_objects(bucket_name, recursive=True))
        
        objects = self._retry_on_error(list_objects)
        
        for obj in objects:
            file_name = obj.object_name
            file_ext = os.path.splitext(file_name)[-1].lower()
            
            if media_type == "all":
                files.append(file_name)
            elif media_type == "image" and file_ext in [".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"]:
                files.append(file_name)
            elif media_type == "video" and file_ext in [".mp4", ".avi", ".mov", ".mkv", ".webm"]:
                files.append(file_name)
            elif media_type == "gif" and file_ext == ".gif":
                files.append(file_name)
        
        return files

    def get_file_by_name(self, bucket_name: str, file_name: str) -> Any:
        """
        Получение файла из MinIO по имени.
        
        Args:
            bucket_name: Имя bucket
            file_name: Имя файла
            
        Returns:
            Поток данных файла
        """
        def get_object():
            return self.client.get_object(bucket_name=bucket_name, object_name=file_name)
        return self._retry_on_error(get_object)

    def get_file_url_by_name(self, bucket_name: str, file_name: str, 
                            expires_hours: int = 1) -> str:
        """
        Получение presigned URL с повторными попытками при ошибках.
        
        Args:
            bucket_name: Имя bucket
            file_name: Имя файла
            expires_hours: Время жизни URL в часах
            
        Returns:
            Presigned URL для доступа к файлу
        """
        expires = timedelta(hours=expires_hours)
        
        def get_presigned_url():
            return self.client.presigned_get_object(bucket_name=bucket_name, object_name=file_name, expires=expires)
        
        return self._retry_on_error(get_presigned_url)

    def load_image_from_stream(self, file_stream: BytesIO) -> Tuple[np.ndarray, np.ndarray]:
        """
        Загрузка изображения из потока.
        
        Args:
            file_stream: Поток данных изображения
            
        Returns:
            Кортеж (image_array, mask), где:
            - image_array: Нормализованный массив изображения (0-1, float32)
            - mask: Маска изображения (0-1, float32)
        """
        image = Image.open(file_stream)
        image_array = np.array(image.convert("RGB")).astype(np.float32) / PIXEL_VALUE_MAX
        
        # Создаем маску если есть альфа-канал
        if "A" in image.getbands():
            mask = np.array(image.getchannel("A")).astype(np.float32) / PIXEL_VALUE_MAX
            mask = NORMALIZED_MAX - mask
        else:
            # Создаем маску того же размера, что и изображение
            mask = np.zeros((image_array.shape[0], image_array.shape[1]), dtype=np.float32)
        
        return image_array, mask

    def load_video_from_stream(self, file_stream: BytesIO) -> List[np.ndarray]:
        """
        Загрузка видео из потока.
        
        Args:
            file_stream: Поток данных видео
            
        Returns:
            Список кадров видео (нормализованные numpy arrays, 0-1, float32)
        """
        temp_file_path = None
        try:
            # Сохраняем поток во временный файл
            with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as temp_file:
                temp_file.write(file_stream.read())
                temp_file_path = temp_file.name
            
            # Читаем видео с помощью imageio
            with imageio.get_reader(temp_file_path) as reader:
                frames = []
                
                for frame in reader:
                    # Конвертируем в формат ComfyUI (float32, 0-1)
                    frame_array = frame.astype(np.float32) / PIXEL_VALUE_MAX
                    frames.append(frame_array)
            
            return frames
            
        finally:
            # Гарантируем удаление временного файла в любом случае
            if temp_file_path:
                try:
                    if os.path.exists(temp_file_path):
                        os.unlink(temp_file_path)
                except Exception as e:
                    logger.warning(f"Не удалось удалить временный файл {temp_file_path}: {e}")

    def load_gif_from_stream(self, file_stream: BytesIO) -> List[np.ndarray]:
        """
        Загрузка GIF из потока.
        
        Args:
            file_stream: Поток данных GIF
            
        Returns:
            Список кадров GIF (нормализованные numpy arrays, 0-1, float32)
        """
        gif = Image.open(file_stream)
        frames = []
        
        try:
            while True:
                # Конвертируем кадр в RGB
                frame = gif.convert("RGB")
                frame_array = np.array(frame).astype(np.float32) / PIXEL_VALUE_MAX
                frames.append(frame_array)
                gif.seek(gif.tell() + 1)
        except EOFError:
            pass
        
        return frames
    
    def put_file_by_path(self, bucket_name: str, file_path: str, 
                        object_name: Optional[str] = None, 
                        content_type: Optional[str] = None) -> Any:
        """
        Загружает файл в Minio по пути к файлу на диске.
        
        Args:
            bucket_name: Имя bucket в Minio
            file_path: Путь к файлу на диске
            object_name: Имя объекта в Minio (если не указано, используется имя файла)
            content_type: MIME тип файла (если не указан, определяется автоматически)
        
        Returns:
            Результат загрузки файла
            
        Raises:
            FileNotFoundError: Если файл не найден
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"Файл не найден: {file_path}")
        
        if object_name is None:
            object_name = os.path.basename(file_path)
        
        if content_type is None:
            content_type, _ = mimetypes.guess_type(file_path)
            if content_type is None:
                content_type = "application/octet-stream"
        
        file_size = os.path.getsize(file_path)
        
        def upload_file():
            with open(file_path, 'rb') as file_data:
                return self.client.put_object(
                    bucket_name=bucket_name,
                    object_name=object_name,
                    data=file_data,
                    length=file_size,
                    content_type=content_type
                )
        
        return self._retry_on_error(upload_file)