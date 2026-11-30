"""Launcher. Run this file: python main.py"""
from multiprocessing import freeze_support

from chessapp.ChessMain import main

if __name__ == "__main__":
    freeze_support()  # needed on Windows if you ever package this as an .exe
    main()