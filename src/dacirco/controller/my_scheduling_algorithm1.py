
import logging
from datetime import datetime, timedelta
from uuid import UUID, uuid4
from typing import List, Tuple, Optional, Set

from dacirco.dataclasses import (
    SchedulerParameters,
    PodParameters,
    VMParameters,
    TCRequest,
    TCWorker,
)
from dacirco.enums import TCWorkerStatus

_logger = logging.getLogger("dacirco.my_scheduling_algorithm1")


class MySchedulingAlgorithm1:
    """
Le worker Warm traite une requete si Idle tant qu'un timer < 15s
Quand Warm est busy, un timer démarre (0 → 15 secondes)
 À 15s : création d'un batch avec 1-4 requêtes (réservées pour le batch)
 Le timer redémarre pour les requêtes restantes

    """

    WARM_KEY = "default"
    BATCH_KEY = "test"

    def __init__(
        self,
        sched_params: SchedulerParameters,
        pod_params: dict[str, PodParameters],
        vm_params: dict[str, VMParameters],
    ) -> None:
        self._sched_params = sched_params
        self._pod_params = pod_params
        self._vm_params = vm_params

        self.MAX_BATCH_SIZE = 4
        self.BATCH_TIMEOUT = timedelta(seconds=15)

        # Batchs : worker_id -> request_ids
        self._batch_workers: dict[UUID, Set[UUID]] = {}
        # Batchs en attente d'un worker
        self._pending_batches: dict[UUID, Set[UUID]] = {}
        # Timer batch
        self._batch_start_time: Optional[datetime] = None

        

    def _get_warm_worker(self, workers: List[TCWorker]) -> Optional[TCWorker]:
        return next((w for w in workers if w.param_key == self.WARM_KEY), None)

    def _get_all_batched_ids(self) -> Set[UUID]:
        """IDs de TOUTES les requêtes dans les batchs (réservées)"""
        all_ids = set()
        for req_ids in self._batch_workers.values():
            all_ids.update(req_ids)
        for req_ids in self._pending_batches.values():
            all_ids.update(req_ids)
        return all_ids

    def _get_non_batched_requests(self, waiting: List[TCRequest]) -> List[TCRequest]:
        """
        Requêtes NON BATCHÉES (disponibles pour Warm)
        """
        batched_ids = self._get_all_batched_ids()
        return [req for req in waiting if req.request_id not in batched_ids]

    def _count_non_batched(self, waiting: List[TCRequest]) -> int:
        return len(self._get_non_batched_requests(waiting))

    def _can_warm_take(self, now: datetime) -> bool:
        """Warm peut prendre SI : pas de timer actif OU timer < 15s"""
        if not self._batch_start_time:
            return True
        elapsed = now - self._batch_start_time
        return elapsed < self.BATCH_TIMEOUT

    def _should_start_timer(self, warm: TCWorker, waiting: List[TCRequest]) -> bool:
        """Démarrer timer SI : Warm busy + requêtes non batchées + pas de timer"""
        if not warm or self._batch_start_time:
            return False
        return warm.status == TCWorkerStatus.busy and self._count_non_batched(waiting) >= 1

    def _should_create_batch(self, waiting: List[TCRequest], now: datetime) -> bool:
        """Créer batch SI : timer >= 15s + au moins 1 requête non batchée"""
        count = self._count_non_batched(waiting)
        if count == 0:
            return False
        
        if self._batch_start_time:
            elapsed = now - self._batch_start_time
            if elapsed >= self.BATCH_TIMEOUT:
                _logger.info(f"[BATCH] Timeout {elapsed.total_seconds():.1f}s → création batch")
                return True
        return False

    def _create_batch(self, waiting: List[TCRequest], now: datetime) -> List[str]:
        """
     Créer batch avec 1-4 requêtes les plus anciennes NON BATCHÉES
        
        """
        non_batched = self._get_non_batched_requests(waiting)
        if not non_batched:
            return []

        _logger.info(f"[BATCH] {len(non_batched)} requêtes non batchées disponibles")

    
        batch_reqs = non_batched[:self.MAX_BATCH_SIZE]
        req_ids = {req.request_id for req in batch_reqs}
        
        _logger.info(f"[BATCH] Création avec {len(req_ids)} requêtes RÉSERVÉES")
        _logger.info(f"[BATCH] IDs: {[str(rid)[:8] for rid in req_ids]}")

        # Créer batch pending
        batch_id = uuid4()
        self._pending_batches[batch_id] = req_ids.copy()

        # Calculer les restantes
        remaining_non_batched = non_batched[self.MAX_BATCH_SIZE:]
        
        if remaining_non_batched:
            self._batch_start_time = now
            _logger.info(f"[TIMER] REDÉMARRE à 0 pour {len(remaining_non_batched)} restantes")
        else:
            self._batch_start_time = None
            _logger.info("[TIMER] Arrêté (plus de requêtes non batchées)")

        return [self.BATCH_KEY]

    def _get_oldest_non_batched_request(self, waiting: List[TCRequest]) -> Optional[TCRequest]:
        """
        Retourne la plus ancienne requête NON BATCHEE
        """
        batched_ids = self._get_all_batched_ids()
        
        # Première requête non batchée = la plus ancienne
        for req in waiting:
            if req.request_id not in batched_ids:
                return req
        return None

    def _assign_to_warm(self, worker: TCWorker, request_id: UUID) -> Tuple[UUID, UUID]:
        """Assigner à Warm"""
        batched_ids = self._get_all_batched_ids()
        if request_id in batched_ids:
            _logger.error(f"[ERREUR] Warm essaie de prendre requête batchée {str(request_id)[:8]}!")
        
        _logger.info(f"[WARM] Assigné: {str(request_id)[:8]}")
        return (worker.worker_id, request_id)

    def _assign_to_batch(self, worker: TCWorker, request_id: UUID) -> Tuple[UUID, UUID]:
        """Assigner au batch"""
        _logger.info(f"[BATCH] Assigné: {str(request_id)[:8]}")
        return (worker.worker_id, request_id)

    def new_request(
        self,
        new_request_id: UUID,
        waiting_requests: List[TCRequest],
        active_requests: List[TCRequest],
        running_workers: List[TCWorker],
    ) -> Tuple[List[str], List[Tuple[UUID, UUID]]]:
        """Nouvelle requête arrive"""
        now = datetime.utcnow()
        new_workers: List[str] = []
        pairs: List[Tuple[UUID, UUID]] = []

        _logger.info(f"[NEW] Requête: {str(new_request_id)[:8]}")



        warm = self._get_warm_worker(running_workers)

        # Créer Warm si n'existe pas
        if not warm:
            _logger.info("[WARM] Création worker Warm")
            new_workers.append(self.WARM_KEY)
            return new_workers, pairs

        # Démarrer timer si Warm busy
        if self._should_start_timer(warm, waiting_requests):
            self._batch_start_time = now
            count = self._count_non_batched(waiting_requests)
            _logger.info(f"[TIMER] Démarrage (Warm busy, {count} requêtes)")

        # Créer batch si timeout atteint
        if self._should_create_batch(waiting_requests, now):
            new_workers.extend(self._create_batch(waiting_requests, now))

        return new_workers, pairs

    def worker_available(
        self,
        worker_id: UUID,
        waiting_requests: List[TCRequest],
        active_requests: List[TCRequest],
        running_workers: List[TCWorker],
    ) -> Tuple[List[UUID], List[Tuple[UUID, UUID]]]:
        """Worker devient disponible"""
        to_delete: List[UUID] = []
        pairs: List[Tuple[UUID, UUID]] = []

        worker = next((w for w in running_workers if w.worker_id == worker_id), None)
        if not worker:
            return to_delete, pairs

        now = datetime.utcnow()
        _logger.info(f"[AVAILABLE] {worker.name} ({worker.param_key})")

        # === BATCH WORKER ===
        if worker.param_key == self.BATCH_KEY:
            if worker_id not in self._batch_workers:
                if self._pending_batches:
                    batch_id = next(iter(self._pending_batches))
                    self._batch_workers[worker_id] = self._pending_batches.pop(batch_id)
                    _logger.info(f"[BATCH] Worker associé au batch")
                else:
                    return to_delete, pairs

            batch_req_ids = self._batch_workers.get(worker_id, set())
            if batch_req_ids:
                req = next(
                    (r for r in waiting_requests if r.request_id in batch_req_ids),
                    None
                )
                if req:
                    pairs.append(self._assign_to_batch(worker, req.request_id))
                    self._batch_workers[worker_id].discard(req.request_id)
                    remaining = len(self._batch_workers[worker_id])
                    _logger.info(f"[BATCH] {remaining} requêtes restantes")
                    
                    if remaining == 0:
                        _logger.info(f"[BATCH] ✓ Batch terminé")
                        del self._batch_workers[worker_id]
                else:
                    if worker_id in self._batch_workers:
                        del self._batch_workers[worker_id]

        # === WARM WORKER ===
        elif worker.param_key == self.WARM_KEY:
            if not waiting_requests:
                _logger.info("[WARM] Aucune requête en attente")
                return to_delete, pairs

            if self._can_warm_take(now):
                oldest = self._get_oldest_non_batched_request(waiting_requests)
                if oldest:
                    _logger.info(f"[WARM] Prend {str(oldest.request_id)[:8]}")
                    pairs.append(self._assign_to_warm(worker, oldest.request_id))

                    remaining = [r for r in waiting_requests if r.request_id != oldest.request_id]
                    remaining_count = self._count_non_batched(remaining)
                    
                    if remaining_count > 0 and not self._batch_start_time:
                        self._batch_start_time = now
                        _logger.info(f"[TIMER] Démarrage ({remaining_count} requêtes)")
                else:
                    _logger.info("[WARM] Aucune requête non batchée disponible")

        return to_delete, pairs

    def periodic_update(
        self,
        waiting_requests: List[TCRequest],
        active_requests: List[TCRequest],
        running_workers: List[TCWorker],
    ) -> Tuple[List[str], List[UUID], List[Tuple[UUID, UUID]]]:
        """Maintenance périodique"""
        now = datetime.utcnow()
        new_workers: List[str] = []
        to_delete: List[UUID] = []
        pairs: List[Tuple[UUID, UUID]] = []

    

        # Nettoyage batchs actifs
        current_ids = {req.request_id for req in waiting_requests}
        for worker_id in list(self._batch_workers.keys()):
            valid = self._batch_workers[worker_id] & current_ids
            self._batch_workers[worker_id] = valid

        # Nettoyage batchs pending
        for batch_id in list(self._pending_batches.keys()):
            valid = self._pending_batches[batch_id] & current_ids
            if valid:
                self._pending_batches[batch_id] = valid
            else:
                del self._pending_batches[batch_id]

        # Assigner à Warm si idle
        warm = self._get_warm_worker(running_workers)
        if warm and warm.status == TCWorkerStatus.idle and waiting_requests:
            if self._can_warm_take(now):
                oldest = self._get_oldest_non_batched_request(waiting_requests)
                if oldest:
                    _logger.info(f"[PERIODIC] Warm idle → assigne {str(oldest.request_id)[:8]}")
                    pairs.append(self._assign_to_warm(warm, oldest.request_id))
                    
                    remaining = [r for r in waiting_requests if r.request_id != oldest.request_id]
                    remaining_count = self._count_non_batched(remaining)
                    
                    if remaining_count > 0 and not self._batch_start_time:
                        self._batch_start_time = now
                        _logger.info(f"[TIMER] Démarrage ({remaining_count} requêtes)")

        # Créer batch si timeout
        if self._should_create_batch(waiting_requests, now):
            new_workers.extend(self._create_batch(waiting_requests, now))

        # Supprimer batch workers idle sans requêtes
        batch_workers = [w for w in running_workers if w.param_key == self.BATCH_KEY]
        for worker in batch_workers:
            wid = worker.worker_id
            has_reqs = wid in self._batch_workers and len(self._batch_workers[wid]) > 0
            
            if not has_reqs and worker.status == TCWorkerStatus.idle:
                if wid in self._batch_workers:
                    del self._batch_workers[wid]
                to_delete.append(wid)
                _logger.info(f"[CLEANUP] ✓ Suppression batch worker")

        # Gestion timer
        if warm and self._should_start_timer(warm, waiting_requests):
            self._batch_start_time = now
            count = self._count_non_batched(waiting_requests)
            _logger.info(f"[TIMER] Démarrage (Warm busy, {count} requêtes)")

        if self._count_non_batched(waiting_requests) == 0 and self._batch_start_time:
            self._batch_start_time = None
            _logger.info("[TIMER] Arrêt")

        return new_workers, to_delete, pairs
