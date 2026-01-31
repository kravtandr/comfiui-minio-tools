from .node import *

NODE_CLASS_MAPPINGS = {
    "Set Minio Config": SetMinioConfig,
    "Save Image To Minio": SaveImageToMinio,
    "Save Video To Minio": SaveVideoToMinio,
    "Save GIF To Minio": SaveGifToMinio,
    "Load Media From Minio": LoadMediaFromMinio,
    "Save File To Minio": SaveFileToMinio,
    "Save Multiple Files To Minio": SaveMultipleFilesToMinio,
    "Extract File Paths": ExtractFilePaths,
    "Delete File By Path": DeleteFileByPath,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "Set Minio Config": "Set Minio Config",
    "Save Image To Minio": "Save Image To Minio",
    "Save Video To Minio": "Save Video To Minio",
    "Save GIF To Minio": "Save GIF To Minio",
    "Load Media From Minio": "Load Media From Minio",
    "Save File To Minio": "Save File To Minio",
    "Save Multiple Files To Minio": "Save Multiple Files To Minio",
    "Extract File Paths": "Extract File Paths",
    "Delete File By Path": "Delete File By Path",
}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
