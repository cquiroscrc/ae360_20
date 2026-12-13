# -*- coding: utf-8 -*-
"""Puente para tareas programadas de recepción FE sin romper el registry.

Los ``ir.cron`` de Odoo 19 delegan en ``ir.actions.server``, que resuelve
``env[model_id.model]`` antes de evaluar el código. Si ``ae360_fe_reception``
no está cargado (o hubo desincronización), ``fe.reception`` no existe y el
cron falla con ``KeyError`` aunque el XML del cron siga en la base.

Este modelo vive en ``ae360_fe`` y solo delega si ``fe.reception`` está
disponible; si no, no hace nada.
"""
from odoo import api, models


class Ae360FeReceptionCronBridge(models.Model):
    _name = "ae360.fe.reception.cron.bridge"
    _description = "Puente cron recepción FE CR (delegación segura)"
    # Dejar `_auto=True` evita mensajes de error del registry al no encontrar tabla.

    @api.model
    def cron_pull_hacienda(self):
        if "fe.reception" not in self.env:
            return
        self.env["fe.reception"].cron_pull_hacienda()

    @api.model
    def cron_alertas_vencimiento(self):
        if "fe.reception" not in self.env:
            return
        self.env["fe.reception"].cron_alertas_vencimiento()

    @api.model
    def cron_auto_responder(self):
        if "fe.reception" not in self.env:
            return
        self.env["fe.reception"].cron_auto_responder()
