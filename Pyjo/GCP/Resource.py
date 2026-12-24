"""
Pyjo.GCP.Resource - Attributes of the platform of Google Cloud
==============================================================
::

    from Pyjo.GCP.Resource import Resource

    print(Resource().detect())

    # Or import the module, as in Google Python Style Guide

    import Pyjo.GCP.Resource

    Pyjo.GCP.Resource.new().detect_p().then(lambda attributes: print(attributes.get('cloud.region'))).wait()

:mod:`Pyjo.GCP.Resource` tells where the program runs on Google Cloud, with the
`attributes of the resource <https://opentelemetry.io/docs/specs/semconv/resource/>`_
of OpenTelemetry, from the environment and the metadata server, as the resource
detector of Google for the SDK of OpenTelemetry does. The Telemetry API rejects
the metrics without ``gcp.project_id``, the project that they are written to, and
without ``cloud.region`` or ``cloud.availability_zone``.

Every platform has ``cloud.provider``, ``gcp``, ``cloud.platform``, and
``cloud.account.id`` and ``gcp.project_id``, the project, and those of its own:

Cloud Run, ``gcp_cloud_run``
    ``cloud.region``, ``faas.name`` of the service, the job or the worker pool,
    ``faas.version`` of its revision, and ``faas.instance``. A function of Cloud
    Run is a service of it. A job has ``gcp.cloud_run.job.execution`` and
    ``gcp.cloud_run.job.task_index``.

Google Kubernetes Engine, ``gcp_kubernetes_engine``
    ``cloud.region`` or ``cloud.availability_zone`` of the cluster,
    ``k8s.cluster.name``, and ``host.id`` of the node. The metadata server does
    not know the pod, whose manifest gives its names in
    ``OTEL_RESOURCE_ATTRIBUTES``.

Compute Engine, ``gcp_compute_engine``
    ``cloud.region``, ``cloud.availability_zone``, ``host.id``, ``host.name``
    and ``host.type``.

The metrics of an application of :mod:`Pyjoyment` get them once its server has
started, before the first export, and the attributes that they have already, as
of ``OTEL_RESOURCE_ATTRIBUTES``, stay as they are: ::

    @app.hook('after_server_start')
    async def after_server_start(server, app):
        attributes = await Pyjo.GCP.Resource.new().detect_p()
        app.metrics.resource = {**attributes, **app.metrics.resource}

See also
--------

:mod:`Pyjo.GCP.Client`, :mod:`Pyjo.GCP.Credentials.Metadata`,
:mod:`Pyjo.Metrics`, https://pyjoyment.dev.

Classes
-------
"""

import Pyjo.Base
import Pyjo.Metrics
import Pyjo.Promise
import Pyjo.Steps

from .Credentials import Metadata

import os

from typing import Any


class Pyjo_GCP_Resource(Pyjo.Base.object):
    """
    :mod:`Pyjo.GCP.Resource` inherits all attributes and methods from
    :mod:`Pyjo.Base` and implements the following new ones.
    """

    def __init__(self, *, metadata: Metadata.object | None = None) -> None:
        """::

            resource = Pyjo.GCP.Resource.new()
            resource = Pyjo.GCP.Resource.new(metadata=Pyjo.GCP.Credentials.Metadata.new(timeout=1, attempts=1))

        Construct a new :mod:`Pyjo.GCP.Resource` object.
        """
        self.metadata = metadata or Metadata.new(metrics=Pyjo.Metrics.new())
        """::

            metadata = resource.metadata

        The metadata server, a new :mod:`Pyjo.GCP.Credentials.Metadata` object
        by default, of whose environment variables ``NO_GCE_CHECK=true`` turns
        it off. The requests of the default one are in no metrics, as those that
        get the attributes would be.
        """

    def detect(self) -> dict[str, Any]:
        """::

            attributes = resource.detect()

        The attributes of the platform, blocking, or an empty dictionary
        outside of Google Cloud, or a :mod:`Pyjo.Exception` of a metadata
        server that does not answer. Outside of Cloud Run, it asks for the
        metadata server first, which takes the time of its attempts where there
        is none.
        """
        return self._steps().run(self.metadata.ua)

    def detect_p(self) -> Pyjo.Promise.object:
        """::

            promise = resource.detect_p()

        Same as :meth:`detect`, but non-blocking, and returns a
        :mod:`Pyjo.Promise` object.
        """
        return self._steps().run_p(self.metadata.ua)

    def _steps(self) -> Pyjo.Steps.object[dict[str, Any]]:
        return Pyjo.Steps.Steps(self._detect())

    async def _detect(self) -> dict[str, Any]:
        metadata = self.metadata
        if metadata.disabled:
            return {}

        # The environment of Cloud Run tells that the server is there
        if (platform := _cloud_run()) is not None:
            platform |= {
                'cloud.region': _last(await metadata.text('instance/region')),
                'faas.instance': await metadata.text('instance/id'),
            }
        else:
            if metadata.detected is None:
                metadata.detected = await metadata.detect()
            if not metadata.detected:
                return {}
            platform = await self._kubernetes_engine() or await self._compute_engine()

        # The detector of Google has no gcp.project_id, which the Telemetry API takes the project of the metrics from
        project = await metadata.text('project/project-id')
        attributes = {
            'cloud.provider': 'gcp',
            'cloud.account.id': project,
            'gcp.project_id': project,
            **platform,
        }
        return {name: value for name, value in attributes.items() if value is not None}

    async def _kubernetes_engine(self) -> dict[str, Any] | None:
        # A cluster on machines of Compute Engine that is not of GKE has no name there
        if 'KUBERNETES_SERVICE_HOST' not in os.environ:
            return None
        if (cluster := await self.metadata.text('instance/attributes/cluster-name')) is None:
            return None

        # A region, as europe-central2, or a zone of it, as europe-central2-a
        location = await self.metadata.text('instance/attributes/cluster-location')
        zone = location is not None and location.count('-') > 1
        return {
            'cloud.platform': 'gcp_kubernetes_engine',
            'cloud.availability_zone' if zone else 'cloud.region': location,
            'k8s.cluster.name': cluster,
            'host.id': await self.metadata.text('instance/id'),
        }

    async def _compute_engine(self) -> dict[str, Any]:
        zone = _last(await self.metadata.text('instance/zone'))
        return {
            'cloud.platform': 'gcp_compute_engine',
            'cloud.availability_zone': zone,
            'cloud.region': zone.rpartition('-')[0] or None if zone is not None else None,
            'host.id': await self.metadata.text('instance/id'),
            'host.name': await self.metadata.text('instance/name'),
            'host.type': _last(await self.metadata.text('instance/machine-type')),
        }


# The service, the job or the worker pool of the environment of Cloud Run
def _cloud_run() -> dict[str, Any] | None:
    env = os.environ
    platform = {'cloud.platform': 'gcp_cloud_run'}
    if (name := env.get('K_SERVICE')) and 'K_CONFIGURATION' in env:
        return {**platform, 'faas.name': name, 'faas.version': env.get('K_REVISION')}
    if name := env.get('CLOUD_RUN_JOB'):
        index = env.get('CLOUD_RUN_TASK_INDEX') or ''
        return {
            **platform,
            'faas.name': name,
            'gcp.cloud_run.job.execution': env.get('CLOUD_RUN_EXECUTION'),
            'gcp.cloud_run.job.task_index': int(index) if index.isdecimal() else None,
        }
    if name := env.get('CLOUD_RUN_WORKER_POOL'):
        return {**platform, 'faas.name': name, 'faas.version': env.get('CLOUD_RUN_REVISION')}
    return None


# The name at the end of a path, as "projects/123/regions/europe-central2"
def _last(path: str | None) -> str | None:
    return path.rpartition('/')[2] or None if path is not None else None


new = Pyjo_GCP_Resource.new
object = Pyjo_GCP_Resource
Resource = Pyjo_GCP_Resource
