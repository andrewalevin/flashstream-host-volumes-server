import logging
import sys
from datetime import datetime

#FORMAT = '%(asctime)s :: %(levelname)s :: %(message)s'
FORMAT = '%(message)s'


class LinuxFormatter(logging.Formatter):

    COLORS = {
        logging.DEBUG: "\033[90m",
        logging.INFO: "\033[32m",
        logging.WARNING: "\033[33m",
        logging.ERROR: "\033[31m",
        logging.CRITICAL: "\033[1;31m",
    }

    RESET = "\033[0m"

    def __init__(self, color=False):
        super().__init__()
        self.color = color

    def format(self, record):
        timestamp = datetime.fromtimestamp(record.created).strftime(
            "%b %d %H:%M:%S"
        )

        level = f"{record.levelname:<8}"

        if self.color:
            color = self.COLORS.get(record.levelno, "")
            level = f"{color} {level}{self.RESET}"

        message = record.getMessage()

        result = f"{timestamp} {level} {message}"

        if record.exc_info:
            result += "\n" + self.formatException(record.exc_info)

        return result

root_logger = logging.getLogger()
root_logger.setLevel(logging.INFO)

if not root_logger.handlers:
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(
        LinuxFormatter(color=sys.stdout.isatty())
    )

    root_logger.addHandler(console)
