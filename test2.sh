#!/bin/bash

SERVER="127.0.0.1:8000"
MINIO_URL="http://10.35.218.21:9001"
MINIO_USER="minio"
MINIO_PASSWORD="pass4minio"

echo "=========================================================================="
echo "          TEST QUALITATIF - 11 REQUÊTES"
echo "=========================================================================="
echo "Scénarios pour évaluer les qualités du scheduler"
echo "Total : Exactement 11 requêtes"
echo ""
echo "Tests réalisés :"
echo "  1. Équité entre tâches légères/lourdes"
echo "  2. Latence sous charge"
echo "  3. Résilience aux patterns irréguliers"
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
    local tag=$4
    
    timestamp=$(date '+%H:%M:%S')
    echo "[$timestamp] $tag: $video | $speed | ${bitrate}k"
    
    curl -s -H "Content-Type: application/json" \
        -d "{\"id_video\":\"$video\", \"bitrate\": $bitrate, \"speed\": \"$speed\"}" \
        -X POST $SERVER/jobs > /dev/null
}

# Recherche de vidéos
echo "Recherche de vidéos disponibles..."
EXISTING_VIDEOS=()
for num in {00..09}; do
    video="vid-$(printf "%02d" $num).mp4"
    if check_video "$video"; then
        EXISTING_VIDEOS+=("$video")
        if [ ${#EXISTING_VIDEOS[@]} -ge 5 ]; then
            break
        fi
    fi
done

if [ ${#EXISTING_VIDEOS[@]} -lt 3 ]; then
    echo "⚠ Utilisation des vidéos par défaut"
    EXISTING_VIDEOS=("vid-00.mp4" "vid-01.mp4" "vid-02.mp4" "vid-03.mp4")
fi

echo "✓ ${#EXISTING_VIDEOS[@]} vidéos disponibles"
echo ""

TOTAL_REQUESTS=0

# =============================================================================
# TEST 1 : ÉQUITÉ ENTRE TÂCHES
# =============================================================================
echo "=========================================================================="
echo "TEST 1 : Équité - Tâche lourde vs légère"
echo "=========================================================================="

echo "1/11 : Tâche LOURDE (bitrate élevé)"
send_request "${EXISTING_VIDEOS[0]}" "ultrafast" 2000 "LOURDE"
TOTAL_REQUESTS=$((TOTAL_REQUESTS + 1))
sleep 2.5

echo "2/11 : Tâche LÉGÈRE (bitrate faible)"
send_request "${EXISTING_VIDEOS[1]}" "fast" 400 "LEGERE"
TOTAL_REQUESTS=$((TOTAL_REQUESTS + 1))
sleep 3.2

echo "3/11 : Tâche MOYENNE"
send_request "${EXISTING_VIDEOS[2]}" "ultrafast" 1200 "MOYENNE"
TOTAL_REQUESTS=$((TOTAL_REQUESTS + 1))
sleep 4.7

# =============================================================================
# TEST 2 : LATENCE SOUS CHARGE
# =============================================================================
echo ""
echo "=========================================================================="
echo "TEST 2 : Latence sous charge - Burst"
echo "=========================================================================="

echo "Burst de 3 requêtes :"
echo "4/11 : Premier"
send_request "${EXISTING_VIDEOS[3]}" "fast" 850 "BURST-1" &
TOTAL_REQUESTS=$((TOTAL_REQUESTS + 1))
sleep 0.4

echo "5/11 : Deuxième"
send_request "${EXISTING_VIDEOS[0]}" "ultrafast" 900 "BURST-2" &
TOTAL_REQUESTS=$((TOTAL_REQUESTS + 1))
sleep 0.4

echo "6/11 : Troisième"
send_request "${EXISTING_VIDEOS[1]}" "fast" 950 "BURST-3" &
TOTAL_REQUESTS=$((TOTAL_REQUESTS + 1))

wait
echo ""
echo "Attente 9 secondes..."
sleep 9

# =============================================================================
# TEST 3 : RÉSILIENCE
# =============================================================================
echo ""
echo "=========================================================================="
echo "TEST 3 : Résilience - Patterns irréguliers"
echo "=========================================================================="

echo "7/11 : Délai 1.8s"
sleep 1.8
send_request "${EXISTING_VIDEOS[2]}" "ultrafast" 550 "IRREG-1"
TOTAL_REQUESTS=$((TOTAL_REQUESTS + 1))

echo "8/11 : Délai 0.3s"
sleep 0.3
send_request "${EXISTING_VIDEOS[3]}" "fast" 1800 "IRREG-2"
TOTAL_REQUESTS=$((TOTAL_REQUESTS + 1))

echo "9/11 : Délai 4.9s"
sleep 4.9
send_request "${EXISTING_VIDEOS[0]}" "ultrafast" 1300 "IRREG-3"
TOTAL_REQUESTS=$((TOTAL_REQUESTS + 1))

# =============================================================================
# TEST 4 : FIN DE CYCLE
# =============================================================================
echo ""
echo "=========================================================================="
echo "TEST 4 : Fin de cycle"
echo "=========================================================================="

echo "10/11 : Avant-dernière"
sleep 5
send_request "${EXISTING_VIDEOS[1]}" "fast" 1100 "FINAL-1"
TOTAL_REQUESTS=$((TOTAL_REQUESTS + 1))

echo "11/11 : Dernière"
sleep 3
send_request "${EXISTING_VIDEOS[2]}" "ultrafast" 750 "FINAL-2"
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
echo ""
echo "Répartition des tests :"
echo "  Test 1 (Équité) : 3 requêtes"
echo "  Test 2 (Latence) : 3 requêtes"
echo "  Test 3 (Résilience) : 3 requêtes"
echo "  Test 4 (Fin cycle) : 2 requêtes"
echo ""
echo "Tests terminés !"
echo "=========================================================================="
