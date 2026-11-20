"""Ejecuta un ciclo de envío de certificados médicos.

Sirve para correrlo a mano o desde un cron, sin levantar el servidor.
"""
from main import process_pending_certificados


if __name__ == "__main__":
    print(process_pending_certificados())
