#!/bin/bash

SERVER="127.0.0.1:8000"
MINIO_URL="http://10.35.218.21:9001"
MINIO_USER="minio"
MINIO_PASSWORD="pass4minio"

echo "Scénarios testés :"
echo "  1. Requêtes séquentielles avec délais variés"
echo "  2. Burst rapide (saturation)"
echo "  3. Requête isolée après 2 secondes"
echo ""
echo "=========================================================================="

# Fonction pour vérifier si une vidéo existe
check_video() {
    local video_name=$1
    curl -s -u "$MINIO_USER:$MINIO_PASSWORD" -I \
        "$MINIO_URL/videos/input-videos/$video_name" 2>/dev/null | grep -q "200 OK"
}

# Fonction pour envoyer une requête
send_request() {
    local video=$1
    local speed=$2
    local bitrate=$3
    
    curl -s -H "Content-Type: application/json" \
        -d "{\"id_video\":\"$video\", \"bitrate\": $bitrate, \"speed\": \"$speed\"}" \
        -X POST $SERVER/jobs > /dev/null
}

# Recherche de vidéos existantes
echo "Recherche de vidéos disponibles..."
EXISTING_VIDEOS=()
for num in {00..09}; do
    video="vid-$(printf "%02d" $num).mp4"
    if check_video "$video"; then
        EXISTING_VIDEOS+=("$video")
        if [ ${#EXISTING_VIDEOS[@]} -ge 8 ]; then
            break
        fi
    fi
done

if [ ${#EXISTING_VIDEOS[@]} -lt 5 ]; then
    echo "⚠ Utilisation des vidéos par défaut"
    EXISTING_VIDEOS=("vid-00.mp4" "vid-01.mp4" "vid-02.mp4" "vid-03.mp4" "vid-04.mp4")
fi

echo "✓ ${#EXISTING_VIDEOS[@]} vidéos disponibles"
echo ""

SPEEDS=("ultrafast" "fast" "medium")
TOTAL_REQUESTS=0

# =============================================================================
# SCÉNARIO 1 : REQUÊTES SÉQUENTIELLES AVEC DÉLAIS VARIÉS
# =============================================================================
echo "=========================================================================="
echo "SCÉNARIO 1 : Requêtes séquentielles avec délais variés"
echo "=========================================================================="
echo "Objectif : Tester comportement avec arrivées espacées (2-5-8s)"
echo ""

DELAYS=(2 5 8)
for i in {0..2}; do
    video="${EXISTING_VIDEOS[$i]}"
    speed="${SPEEDS[$((i % 3))]}"
    bitrate=$((800 + (i * 100)))
    
    echo "[${DELAYS[$i]}s] $video - $speed - ${bitrate}k - $(date +%H:%M:%S)"
    send_request "$video" "$speed" "$bitrate"
    TOTAL_REQUESTS=$((TOTAL_REQUESTS + 1))
    
    if [ $i -lt 2 ]; then
        sleep ${DELAYS[$i]}
    fi
done

echo ""
echo "Attente 12 secondes..."
sleep 12

# =============================================================================
# SCÉNARIO 2 : BURST RAPIDE (SATURATION)
# =============================================================================
echo ""
echo "=========================================================================="
echo "SCÉNARIO 2 : Burst rapide - Saturation du système"
echo "=========================================================================="
echo "Objectif : Envoyer 6 requêtes très rapidement (0.5s entre chaque)"
echo ""

echo "Envoi de 6 requêtes en burst..."
for i in {0..5}; do
    video_idx=$((i % ${#EXISTING_VIDEOS[@]}))
    video="${EXISTING_VIDEOS[$video_idx]}"
    speed="${SPEEDS[$((i % 3))]}"
    bitrate=$((600 + (i * 50)))
    
    echo "Burst-$((i+1)): $video - $speed - ${bitrate}k" 
    send_request "$video" "$speed" "$bitrate" &
    TOTAL_REQUESTS=$((TOTAL_REQUESTS + 1))
    sleep 0.5
done
wait

echo ""
echo "Attente 2 secondes..."
sleep 2

# =============================================================================
# SCÉNARIO 3 : REQUÊTE ISOLÉE APRÈS 2 SECONDES
# =============================================================================
echo ""
echo "=========================================================================="
echo "SCÉNARIO 3 : Requête isolée après 2 secondes"
echo "=========================================================================="
echo "Objectif : Tester comportement avec une requête unique après saturation"
echo ""

# Envoi d'une seule requête 2 secondes après le burst
video="${EXISTING_VIDEOS[0]}"
speed="medium"
bitrate=1000

echo "Envoi d'une seule requête :"
echo "  $video - $speed - ${bitrate}k - $(date +%H:%M:%S)"
send_request "$video" "$speed" "$bitrate"
TOTAL_REQUESTS=$((TOTAL_REQUESTS + 1))

echo ""
echo "Attente finale de 15 secondes..."
sleep 15

# =============================================================================
# RÉCAPITULATIF
# =============================================================================
echo ""
echo "=========================================================================="
echo "RÉCAPITULATIF"
echo "=========================================================================="
echo "Total des requêtes envoyées : $TOTAL_REQUESTS"
echo "Détail par scénario :"
echo "  Scénario 1 : 3 requêtes"
echo "  Scénario 2 : 6 requêtes"
echo "  Scénario 3 : 1 requête"
echo ""
echo "Tests terminés ! Vérifiez les logs du scheduler."
echo "===================================================
