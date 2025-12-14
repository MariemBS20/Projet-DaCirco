import pytest
from datetime import datetime, timedelta
from uuid import uuid4
from unittest.mock import Mock, patch

from dacirco.dataclasses import (
    SchedulerParameters,
    PodParameters,
    VMParameters,
    TCRequest,
    TCWorker,
)
from dacirco.enums import TCWorkerStatus
from dacirco.controller.my_scheduling_algorithm1 import MySchedulingAlgorithm1


@pytest.fixture
def scheduler():
    """Fixture pour créer une instance de l'algorithme"""
    sched_params = Mock(spec=SchedulerParameters)
    pod_params = {
        "default": Mock(spec=PodParameters),
        "test": Mock(spec=PodParameters),
    }
    vm_params = {
        "default": Mock(spec=VMParameters),
        "test": Mock(spec=VMParameters),
    }
    return MySchedulingAlgorithm1(sched_params, pod_params, vm_params)


@pytest.fixture
def mock_warm_worker():
    """Fixture pour créer un worker Warm"""
    return TCWorker(
        worker_id=uuid4(),
        name="warm-worker",
        param_key="default",
        status=TCWorkerStatus.idle,
        t_created=datetime.utcnow(),
    )


@pytest.fixture
def mock_batch_worker():
    """Fixture pour créer un worker Batch"""
    return TCWorker(
        worker_id=uuid4(),
        name="batch-worker",
        param_key="test",
        status=TCWorkerStatus.idle,
        t_created=datetime.utcnow(),
    )


@pytest.fixture
def mock_request():
    """Fixture pour créer une requête"""
    return TCRequest(
        request_id=uuid4(),
        input_video="test.mp4",
        output_video="output.mp4",
        bitrate=5000,
        speed="medium",
    )


class TestCriticalScenarios:
    """Tests des 10 scénarios critiques de l'algorithme"""

    def test_1_warm_worker_creation_on_first_request(self, scheduler, mock_request):
        """
        TEST 1: Création automatique du worker Warm
        Scénario: Première requête arrive, aucun worker n'existe
        Critique: Point d'entrée de l'algorithme
        """
        new_workers, pairs = scheduler.new_request(
            mock_request.request_id,
            [mock_request],
            [],
            []
        )
        
        assert "default" in new_workers, "Le worker Warm doit être créé"
        assert len(pairs) == 0, "Aucune assignation immédiate à la création"

    def test_2_warm_takes_oldest_request_fifo(self, scheduler, mock_warm_worker):
        """
        TEST 2: Respect de l'ordre FIFO par le worker Warm
        Scénario: 3 requêtes en attente, Warm devient disponible
        Critique: Garantit l'équité du traitement
        """
        req1 = TCRequest(
            request_id=uuid4(),
            input_video="test1.mp4",
            output_video="output1.mp4",
            bitrate=5000,
            speed="medium",
        )
        req2 = TCRequest(
            request_id=uuid4(),
            input_video="test2.mp4",
            output_video="output2.mp4",
            bitrate=5000,
            speed="medium",
        )
        req3 = TCRequest(
            request_id=uuid4(),
            input_video="test3.mp4",
            output_video="output3.mp4",
            bitrate=5000,
            speed="medium",
        )
        
        to_delete, pairs = scheduler.worker_available(
            mock_warm_worker.worker_id,
            [req1, req2, req3],
            [],
            [mock_warm_worker]
        )
        
        assert len(pairs) == 1, "Une seule requête doit être assignée"
        assert pairs[0][1] == req1.request_id, "La première requête (FIFO) doit être prise"

    def test_3_timer_starts_when_warm_busy(self, scheduler, mock_request):
        """
        TEST 3: Démarrage du timer de 15 secondes
        Scénario: Warm devient busy avec requêtes en attente
        Critique: Mécanisme central de batching
        """
        warm_busy = TCWorker(
            worker_id=uuid4(),
            name="warm-worker",
            param_key="default",
            status=TCWorkerStatus.busy,
            t_created=datetime.utcnow(),
        )
        
        req2 = TCRequest(
            request_id=uuid4(),
            input_video="test2.mp4",
            output_video="output2.mp4",
            bitrate=5000,
            speed="medium",
        )
        
        with patch('dacirco.controller.my_scheduling_algorithm1.datetime') as mock_dt:
            now = datetime(2024, 1, 1, 12, 0, 0)
            mock_dt.utcnow.return_value = now
            
            scheduler.new_request(
                req2.request_id,
                [mock_request, req2],
                [],
                [warm_busy]
            )
            
            assert scheduler._batch_start_time == now, "Le timer doit démarrer"

    def test_4_batch_created_after_15_seconds(self, scheduler):
        """
        TEST 4: Création d'un batch après timeout
        Scénario: Timer atteint 15s avec 5 requêtes disponibles
        Critique: Déclenchement du batching
        """
        requests = [
            TCRequest(
                request_id=uuid4(),
                input_video=f"test{i}.mp4",
                output_video=f"output{i}.mp4",
                bitrate=5000,
                speed="medium",
            )
            for i in range(5)
        ]
        
        with patch('dacirco.controller.my_scheduling_algorithm1.datetime') as mock_dt:
            start_time = datetime(2024, 1, 1, 12, 0, 0)
            timeout_time = start_time + timedelta(seconds=15)
            
            scheduler._batch_start_time = start_time
            mock_dt.utcnow.return_value = timeout_time
            
            assert scheduler._should_create_batch(requests, timeout_time) is True
            
            # Créer le batch
            new_workers = scheduler._create_batch(requests, timeout_time)
            
            assert "test" in new_workers, "Un worker Batch doit être créé"
            assert len(scheduler._pending_batches) == 1, "Un batch pending doit exister"

    def test_5_batch_size_limited_to_4_requests(self, scheduler):
        """
        TEST 5: Limite de taille de batch (MAX_BATCH_SIZE)
        Scénario: 10 requêtes disponibles au timeout
        Critique: Respect de la contrainte MAX_BATCH_SIZE=4
        """
        requests = [
            TCRequest(
                request_id=uuid4(),
                input_video=f"test{i}.mp4",
                output_video=f"output{i}.mp4",
                bitrate=5000,
                speed="medium",
            )
            for i in range(10)
        ]
        
        with patch('dacirco.controller.my_scheduling_algorithm1.datetime') as mock_dt:
            now = datetime(2024, 1, 1, 12, 0, 0)
            mock_dt.utcnow.return_value = now
            
            new_workers = scheduler._create_batch(requests, now)
            
            batch_id = next(iter(scheduler._pending_batches))
            assert len(scheduler._pending_batches[batch_id]) == 4, "Le batch doit contenir exactement 4 requêtes"

    def test_6_timer_restarts_after_batch_creation(self, scheduler):
        """
        TEST 6: Redémarrage du timer après création de batch
        Scénario: Batch de 4 créé sur 6 requêtes, 2 restent
        Critique: Continuité du processus de batching
        """
        requests = [
            TCRequest(
                request_id=uuid4(),
                input_video=f"test{i}.mp4",
                output_video=f"output{i}.mp4",
                bitrate=5000,
                speed="medium",
            )
            for i in range(6)
        ]
        
        with patch('dacirco.controller.my_scheduling_algorithm1.datetime') as mock_dt:
            now = datetime(2024, 1, 1, 12, 0, 0)
            mock_dt.utcnow.return_value = now
            
            scheduler._create_batch(requests, now)
            
            assert scheduler._batch_start_time == now, "Le timer doit redémarrer pour les requêtes restantes"
            assert scheduler._count_non_batched(requests) == 2, "2 requêtes doivent rester non batchées"

    def test_7_warm_does_not_take_batched_requests(self, scheduler, mock_warm_worker):
        """
        TEST 7: Séparation stricte requêtes batchées/non-batchées
        Scénario: req1 est batchée, req2 est libre, Warm devient disponible
        Critique: Évite la double assignation (bug critique)
        """
        req1 = TCRequest(
            request_id=uuid4(),
            input_video="test1.mp4",
            output_video="output1.mp4",
            bitrate=5000,
            speed="medium",
        )
        req2 = TCRequest(
            request_id=uuid4(),
            input_video="test2.mp4",
            output_video="output2.mp4",
            bitrate=5000,
            speed="medium",
        )
        
        # Réserver req1 pour un batch
        batch_id = uuid4()
        scheduler._pending_batches[batch_id] = {req1.request_id}
        
        to_delete, pairs = scheduler.worker_available(
            mock_warm_worker.worker_id,
            [req1, req2],
            [],
            [mock_warm_worker]
        )
        
        assert len(pairs) == 1, "Une seule requête doit être assignée"
        assert pairs[0][1] == req2.request_id, "Warm doit prendre req2, PAS req1 (batchée)"

    def test_8_batch_worker_processes_all_requests(self, scheduler, mock_batch_worker):
        """
        TEST 8: Traitement complet d'un batch
        Scénario: Worker Batch traite 3 requêtes séquentiellement
        Critique: Cycle de vie complet d'un batch
        """
        req_ids = [uuid4() for _ in range(3)]
        requests = [
            TCRequest(
                request_id=rid,
                input_video=f"test{i}.mp4",
                output_video=f"output{i}.mp4",
                bitrate=5000,
                speed="medium",
            )
            for i, rid in enumerate(req_ids)
        ]
        
        scheduler._batch_workers[mock_batch_worker.worker_id] = set(req_ids)
        
        # Traiter les 3 requêtes
        for i in range(3):
            to_delete, pairs = scheduler.worker_available(
                mock_batch_worker.worker_id,
                requests[i:],
                [],
                [mock_batch_worker]
            )
            assert len(pairs) == 1, f"Requête {i+1}/3 doit être assignée"
        
        assert mock_batch_worker.worker_id not in scheduler._batch_workers, "Le batch doit être supprimé après la dernière requête"

    def test_9_periodic_update_assigns_and_cleans(self, scheduler, mock_warm_worker, mock_batch_worker):
        """
        TEST 9: Maintenance périodique complète
        Scénario: periodic_update assigne à Warm idle et supprime worker Batch vide
        Critique: Nettoyage et maintien de l'état cohérent
        """
        req = TCRequest(
            request_id=uuid4(),
            input_video="test.mp4",
            output_video="output.mp4",
            bitrate=5000,
            speed="medium",
        )
        
        # Batch worker vide à supprimer
        scheduler._batch_workers[mock_batch_worker.worker_id] = set()
        
        new_workers, to_delete, pairs = scheduler.periodic_update(
            [req],
            [],
            [mock_warm_worker, mock_batch_worker]
        )
        
        assert len(pairs) == 1, "Warm idle doit recevoir la requête"
        assert pairs[0] == (mock_warm_worker.worker_id, req.request_id)
        assert mock_batch_worker.worker_id in to_delete, "Worker Batch vide doit être supprimé"

    def test_10_timer_stops_when_all_batched(self, scheduler):
        """
        TEST 10: Arrêt du timer quand plus de requêtes disponibles
        Scénario: 3 requêtes, toutes batchées, plus rien pour Warm
        Critique: Évite un timer inutile
        """
        requests = [
            TCRequest(
                request_id=uuid4(),
                input_video=f"test{i}.mp4",
                output_video=f"output{i}.mp4",
                bitrate=5000,
                speed="medium",
            )
            for i in range(3)
        ]
        
        with patch('dacirco.controller.my_scheduling_algorithm1.datetime') as mock_dt:
            now = datetime(2024, 1, 1, 12, 0, 0)
            mock_dt.utcnow.return_value = now
            
            # Créer batch avec les 3 requêtes
            scheduler._create_batch(requests, now)
            
            assert scheduler._batch_start_time is None, "Le timer doit s'arrêter (plus de requêtes non batchées)"
