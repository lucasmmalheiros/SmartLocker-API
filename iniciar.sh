#!/bin/bash
# Script de inicialização da API Smart Locker para Linux / Termux (Android)

echo "🚀 Iniciando Smart Locker API no Linux/Termux..."

# Executa o servidor Uvicorn escutando em todas as interfaces de rede (0.0.0.0) na porta 8000
uvicorn app.main:app --host 0.0.0.0 --port 8000