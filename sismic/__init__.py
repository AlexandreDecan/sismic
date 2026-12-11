import importlib.metadata

__package__ = "sismic"
__version__ = importlib.metadata.version(__package__)
__licence__ = importlib.metadata.metadata(__package__)["License"]
__author__ = importlib.metadata.metadata(__package__)["Author"]
__url__ = importlib.metadata.metadata(__package__)["Home-page"]
__description__ = importlib.metadata.metadata(__package__)["Summary"]


