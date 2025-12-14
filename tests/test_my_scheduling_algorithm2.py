import pytest
from datetime import datetime, timedelta
from random import choice
from uuid import uuid4
from collections.abc import Callable

from dacirco.dataclasses import (
    PodParameters,
    SchedulerParameters,
    TCWorker,
    VMParameters,
    TCRequest,
)
from dacirco.controller.my_scheduling_algorithm2 import MySchedulingAlgorithm2
from dacirco.enums import AlgorithmName, RunnerType, TCRequestStatus, TCWorkerStatus


# =====================================================================
# FIXTURES — Configuration de base pour tous les tests
# =====================================================================

@pytest.fixture
def params() -> (
    tuple[SchedulerParameters, dict[str, PodParameters], dict[str, VMParameters]]
):
    """
    Configuration du scheduler avec 3 workers max .
    Cette fixture fournit les paramètres nécessaires à l'initialisation de l'algo.
    """
    sched_params = SchedulerParameters(
        max_workers=3,  # 3 workers maximum
        call_interval=10,
        max_idle_time=20,
        algorithm=AlgorithmName.my_scheduling_algorithm2,
        concentrate_workers=True,
        spread_workers=False,
        runner_type=RunnerType.vm,
    )

    pod_params = {
        "default": PodParameters(
            image="dacirco-worker",
            cpu_request="100m",
            memory_request="100Mi",
            cpu_limit="500m",
            memory_limit="500Mi",
            node_selector="",
        )
    }

    vm_params = {
        "default": VMParameters(
            image="dacirco-worker",
            flavor="m1.small",
            key="dacirco",
            security_group="dacirco",
            network="dacirco",
        )
    }

    return sched_params, pod_params, vm_params


@pytest.fixture
def my_algo(
    params: tuple[
        SchedulerParameters, dict[str, PodParameters], dict[str, VMParameters]
    ],
) -> MySchedulingAlgorithm2:
    """Instancie ton algorithme de scheduling avec les paramètres définis."""
    return MySchedulingAlgorithm2(*params)


@pytest.fixture
def new_request() -> Callable[[int, float, TCRequestStatus], TCRequest]:
    """
    Factory pour créer des requêtes de test.
    
    Args:
        bitrate: Le bitrate de la vidéo 
        wait_seconds: Temps d'attente simulé
        status: État de la requête 
    
    Returns:
        Une TCRequest avec les paramètres spécifiés
    """
    def _new_request(
        bitrate: int,
        wait_seconds: float = 0,
        status: TCRequestStatus = TCRequestStatus.waiting,
    ) -> TCRequest:

        request_id = uuid4()
        speed = choice(["fast", "ultrafast"])

        # Simuler une requête reçue il y a X secondes
        t_received = datetime.now() - timedelta(seconds=wait_seconds)

        return TCRequest(
            request_id=request_id,
            input_video=f"input_{bitrate}.mp4",
            output_video=f"output_{bitrate}.mp4",
            t_received=t_received,
            bitrate=bitrate,
            speed=speed,
            status=status,
        )

    return _new_request


@pytest.fixture
def new_worker() -> Callable[[int, TCWorkerStatus], TCWorker]:
    """
    Factory pour créer des workers de test.
    
    Args:
        n: Numéro du worker (pour identification)
        status: État du worker (idle, busy, stopped)
    
    Returns:
        Un TCWorker avec l'état spécifié
    """
    def _new_worker(n: int, status: TCWorkerStatus) -> TCWorker:
        worker_id = uuid4()
        return TCWorker(
            worker_id=worker_id,
            name=f"worker_{n}",
            param_key="default",
            t_created=datetime.now(),
            status=status,
        )

    return _new_worker


# =====================================================================
# TESTS — NEW_REQUEST
# =====================================================================

def test_new_request_no_requests(my_algo: MySchedulingAlgorithm2):
    """
    TEST: Appeler new_request() sans aucune requête en attente.
    ATTENDU: Aucun worker créé, aucune assignation.
    """
    waiting_requests = []
    active_requests = []
    running_workers = []
    new_request_id = uuid4()

    new_workers, pairs = my_algo.new_request(
        new_request_id, waiting_requests, active_requests, running_workers
    )

    assert new_workers == []
    assert pairs == []


def test_new_request_assign_free_worker(
    my_algo: MySchedulingAlgorithm2,
    new_request,
    new_worker,
):
    """
    TEST: Une requête arrive et un worker est déjà idle (disponible).
    ATTENDU: La requête est immédiatement assignée au worker libre.
             Aucun nouveau worker n'est créé.
    """
    req = new_request(bitrate=5000)
    waiting_requests = [req]
    active_requests = []
    running_workers = [new_worker(1, TCWorkerStatus.idle)]

    worker = running_workers[0]

    new_workers, pairs = my_algo.new_request(
        req.request_id,
        waiting_requests,
        active_requests,
        running_workers,
    )

    assert new_workers == []  # Pas de création car worker déjà dispo
    assert pairs == [(worker.worker_id, req.request_id)]  # Assignation directe


def test_new_request_create_first_worker(
    my_algo: MySchedulingAlgorithm2,
    new_request,
):
    """
    TEST: Une requête arrive et AUCUN worker n'existe encore.
    ATTENDU: Création du PREMIER worker uniquement.
             Pas d'assignation immédiate (le worker n'existe pas encore dans le système).
    
    NOTE: L'assignation se fera plus tard via worker_available() quand le worker sera prêt.
    """
    req = new_request(bitrate=3000)
    waiting_requests = [req]
    active_requests = []
    running_workers = []  # Aucun worker au démarrage

    new_workers, pairs = my_algo.new_request(
        req.request_id,
        waiting_requests,
        active_requests,
        running_workers,
    )

    assert new_workers == ["default"]  # Création du 1er worker
    assert pairs == []  # Pas d'assignation car worker pas encore prêt


def test_new_request_multiple_requests_one_worker(
    my_algo,
    new_request,
    new_worker,
):
    """
    TEST: 3 requêtes arrivent simultanément, 1 seul worker idle existe.
    ATTENDU: La requête avec le bitrate le plus élevé est assignée en premier.
             Les 2 autres restent en attente (seront traitées par periodic_update).
    
    PRIORITÉ = bitrate * 0.7 + waiting_time * 0.3
    Ici waiting_time = 0 pour toutes, donc tri par bitrate uniquement.
    """
    req_low = new_request(bitrate=1000)     # Priorité: 700
    req_mid = new_request(bitrate=5000)     # Priorité: 3500
    req_high = new_request(bitrate=8000)    # Priorité: 5600 LA PLUS HAUTE

    waiting_requests = [req_low, req_mid, req_high]
    active_requests = []
    running_workers = [new_worker(1, TCWorkerStatus.idle)]

    worker = running_workers[0]

    new_workers, pairs = my_algo.new_request(
        req_high.request_id,
        waiting_requests,
        active_requests,
        running_workers,
    )

    # Seule req_high doit être assignée (priorité la plus haute)
    assert new_workers == []
    assert pairs == [(worker.worker_id, req_high.request_id)]


def test_new_request_max_workers_reached(
    my_algo,
    new_request,
    new_worker,
):
    """
    TEST: Une nouvelle requête arrive mais les 3 workers max sont déjà busy.
    ATTENDU: Aucun nouveau worker créé (limite atteinte).
             Aucune assignation possible (tous occupés).
             La requête restera en attente pour periodic_update().
    """
    req = new_request(bitrate=4000)
    waiting_requests = [req]
    active_requests = []
    running_workers = [
        new_worker(1, TCWorkerStatus.busy),
        new_worker(2, TCWorkerStatus.busy),
        new_worker(3, TCWorkerStatus.busy),  #3 workers = max atteint
    ]

    new_workers, pairs = my_algo.new_request(
        req.request_id,
        waiting_requests,
        active_requests,
        running_workers,
    )

    assert new_workers == []  # Pas de création (max atteint)
    assert pairs == []  # Aucune assignation possible


# =====================================================================
# TESTS — WORKER_AVAILABLE
# =====================================================================

def test_worker_available_no_waiting_requests(my_algo, new_worker):
    """
    TEST: Un worker devient disponible mais il n'y a aucune requête en attente.
    ATTENDU: Le worker est marqué pour suppression (inutile de le garder).
             Aucune assignation.
    """
    worker = new_worker(1, TCWorkerStatus.idle)
    waiting_requests = []
    active_requests = []
    running_workers = [worker]

    workers_to_delete, pairs = my_algo.worker_available(
        worker.worker_id,
        waiting_requests,
        active_requests,
        running_workers,
    )

    assert workers_to_delete == [worker.worker_id]  # Worker supprimé
    assert pairs == []


def test_worker_available_assign_highest_priority(
    my_algo,
    new_worker,
    new_request,
):
    """
    TEST: Un worker devient disponible et plusieurs requêtes attendent.
    ATTENDU: Le worker prend la requête avec la PRIORITÉ LA PLUS HAUTE.
    
    Ici: req_high (bitrate=9000) > req_low (bitrate=2000)
    """
    req_low = new_request(bitrate=2000)
    req_high = new_request(bitrate=9000)
    worker = new_worker(1, TCWorkerStatus.idle)

    waiting_requests = [req_low, req_high]
    active_requests = []
    running_workers = [worker]

    workers_to_delete, pairs = my_algo.worker_available(
        worker.worker_id,
        waiting_requests,
        active_requests,
        running_workers,
    )

    assert workers_to_delete == []
    assert pairs == [(worker.worker_id, req_high.request_id)]  # Prend req_high


def test_worker_available_priority_with_waiting_time(
    my_algo,
    new_worker,
    new_request,
):
    """
    TEST: Un worker disponible, 2 requêtes avec bitrate similaire mais temps d'attente différents.
    ATTENDU: La requête qui attend le plus longtemps est prioritaire.
    
    CALCUL PRIORITÉ:
    - req_new: 3000 * 0.7 + 0 * 0.3 = 2100
    - req_old: 3000 * 0.7 + 50 * 0.3 = 2100 + 15 = 2115 PLUS HAUTE
    """
    req_new = new_request(bitrate=3000, wait_seconds=0)   # Vient d'arriver
    req_old = new_request(bitrate=3000, wait_seconds=50)  # Attend depuis 50 sec
    worker = new_worker(1, TCWorkerStatus.idle)

    waiting_requests = [req_new, req_old]
    active_requests = []
    running_workers = [worker]

    workers_to_delete, pairs = my_algo.worker_available(
        worker.worker_id,
        waiting_requests,
        active_requests,
        running_workers,
    )

    assert workers_to_delete == []
    assert pairs == [(worker.worker_id, req_old.request_id)]  # req_old prioritaire


# =====================================================================
# TESTS — PERIODIC_UPDATE
# =====================================================================

def test_periodic_update_delete_idle_workers(my_algo, new_worker):
    """
    TEST: periodic_update() appelé sans requêtes en attente, mais workers idle/stopped existent.
    ATTENDU: Tous les workers idle/stopped sont supprimés (économie de ressources).
    """
    waiting_requests = []
    active_requests = []
    running_workers = [
        new_worker(1, TCWorkerStatus.idle),
        new_worker(2, TCWorkerStatus.stopped),
        new_worker(3, TCWorkerStatus.busy),  # Celui-ci NE doit PAS être supprimé
    ]

    new_workers, to_delete, pairs = my_algo.periodic_update(
        waiting_requests,
        active_requests,
        running_workers,
    )

    assert new_workers == []
    # Seuls workers 1 et 2 sont supprimés (idle/stopped)
    assert set(to_delete) == {running_workers[0].worker_id, running_workers[1].worker_id}
    assert pairs == []


def test_periodic_update_assign_free_workers(
    my_algo, new_request, new_worker
):
    """
    TEST: periodic_update() avec 2 requêtes en attente et 2 workers libres.
    ATTENDU: Les 2 requêtes sont assignées aux 2 workers par ordre de priorité.
             Pas de création de nouveau worker.
    """
    req_low = new_request(bitrate=1500)
    req_high = new_request(bitrate=6000)
    waiting_requests = [req_low, req_high]
    active_requests = []
    running_workers = [
        new_worker(1, TCWorkerStatus.idle),
        new_worker(2, TCWorkerStatus.idle),
    ]

    new_workers, to_delete, pairs = my_algo.periodic_update(
        waiting_requests,
        active_requests,
        running_workers,
    )

    assert new_workers == []  # Pas besoin de créer
    assert to_delete == []
    # req_high assignée en premier (priorité plus haute)
    assert len(pairs) == 2
    assert pairs[0][1] == req_high.request_id
    assert pairs[1][1] == req_low.request_id


def test_periodic_update_create_worker_after_40s(
    my_algo, new_request, new_worker
):
    """
    TEST: Une requête attend depuis >40 sec et AUCUN worker n'est libre.
    ATTENDU: Un nouveau worker est créé automatiquement (autoscaling).
             Condition: waiting_time > 40 ET aucun worker idle ET max_workers pas atteint.
    
    SCÉNARIO: 
    - 1 worker busy (en train de traiter une requête)
    - 1 requête attend depuis 50 secondes
    - Limite max pas atteinte (1 < 3 workers)
    → Création d'un 2e worker
    """
    req = new_request(bitrate=5000, wait_seconds=50)  # Attend depuis 50 sec > 40
    waiting_requests = [req]
    active_requests = []
    running_workers = [new_worker(1, TCWorkerStatus.busy)]  # Worker occupé

    new_workers, to_delete, pairs = my_algo.periodic_update(
        waiting_requests,
        active_requests,
        running_workers,
    )

    assert new_workers == ["default"]  # Création automatique du 2e worker
    assert to_delete == []
    assert pairs == []  # Pas d'assignation (worker pas encore prêt)


def test_periodic_update_no_scaling_if_worker_free(
    my_algo, new_request, new_worker
):
    """
    TEST: Une requête attend >40 sec MAIS un worker est libre.
    ATTENDU: Pas de création de worker (un worker libre peut prendre la requête).
             La requête est assignée au worker libre.
    
    LOGIQUE: On ne scale que si AUCUN worker n'est disponible.
    """
    req = new_request(bitrate=4000, wait_seconds=50)  # Attend 50 sec
    waiting_requests = [req]
    active_requests = []
    running_workers = [
        new_worker(1, TCWorkerStatus.busy),
        new_worker(2, TCWorkerStatus.idle),  #Un worker libre existe
    ]

    new_workers, to_delete, pairs = my_algo.periodic_update(
        waiting_requests,
        active_requests,
        running_workers,
    )

    assert new_workers == []  # Pas de création (worker idle disponible)
    assert to_delete == []
    assert pairs == [(running_workers[1].worker_id, req.request_id)]


def test_periodic_update_max_workers_no_scaling(
    my_algo, new_request, new_worker
):
    """
    TEST: Requête attend >40 sec mais les 3 workers max sont déjà actifs.
    ATTENDU: Aucun worker supplémentaire créé (limite max_workers atteinte).
             La requête continue d'attendre.
    """
    req = new_request(bitrate=7000, wait_seconds=50)
    waiting_requests = [req]
    active_requests = []
    running_workers = [
        new_worker(1, TCWorkerStatus.busy),
        new_worker(2, TCWorkerStatus.busy),
        new_worker(3, TCWorkerStatus.busy),  #3 workers = max
    ]

    new_workers, to_delete, pairs = my_algo.periodic_update(
        waiting_requests,
        active_requests,
        running_workers,
    )

    assert new_workers == []  # Pas de création (max atteint)
    assert to_delete == []
    assert pairs == []  # Requête continue d'attendre


def test_periodic_update_multiple_requests_priority_order(
    my_algo, new_request, new_worker
):
    """
    TEST: 3 requêtes en attente, 1 worker libre → vérifier l'ordre de priorité.
    ATTENDU: Le worker prend la requête avec la PLUS HAUTE priorité.
    
    PRIORITÉS:
    - req1: 9000 * 0.7 + 10 * 0.3 = 6300 + 3 = 6303 ← LA PLUS HAUTE
    - req2: 5000 * 0.7 + 5 * 0.3 = 3500 + 1.5 = 3501.5
    - req3: 2000 * 0.7 + 0 * 0.3 = 1400
    """
    req1 = new_request(bitrate=9000, wait_seconds=10)  # Haute priorité
    req2 = new_request(bitrate=5000, wait_seconds=5)   # Moyenne
    req3 = new_request(bitrate=2000, wait_seconds=0)   # Basse

    waiting_requests = [req3, req2, req1]  # Ordre aléatoire
    active_requests = []
    running_workers = [new_worker(1, TCWorkerStatus.idle)]

    new_workers, to_delete, pairs = my_algo.periodic_update(
        waiting_requests,
        active_requests,
        running_workers,
    )

    assert new_workers == []
    assert to_delete == []
    # req1 doit être assignée en premier (priorité la plus haute)
    assert pairs == [(running_workers[0].worker_id, req1.request_id)]
