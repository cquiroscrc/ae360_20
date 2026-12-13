# -*- coding: utf-8 -*-

from odoo import _, api, fields, models
from odoo.exceptions import UserError
import logging

_logger = logging.getLogger(__name__)

class AE360ImpresoraDetectarWizard(models.TransientModel):
    """Wizard para detectar impresoras de red"""
    
    _name = "ae360.impresora.detectar.wizard"
    _description = "Detectar impresoras de red"

    empresa_id = fields.Many2one(
        "res.company", 
        string="Empresa", 
        default=lambda self: self.env.company
    )
    
    rango_ip_inicio = fields.Char(
        string="IP de inicio", 
        default="192.168.1.1",
        help="Primera IP del rango a escanear"
    )
    
    rango_ip_fin = fields.Char(
        string="IP final", 
        default="192.168.1.254",
        help="Última IP del rango a escanear"
    )
    
    puertos = fields.Char(
        string="Puertos a escanear", 
        default="9100,515,631",
        help="Puertos separados por comas (ej: 9100,515,631)"
    )
    
    timeout = fields.Float(
        string="Timeout (segundos)", 
        default=1.0,
        help="Tiempo de espera por IP"
    )
    
    def action_detectar(self):
        """Ejecuta la detección de impresoras de red"""
        self.ensure_one()
        
        # Validar rango de IP
        try:
            inicio = self.rango_ip_inicio.split('.')
            fin = self.rango_ip_fin.split('.')
            if len(inicio) != 4 or len(fin) != 4:
                raise UserError(_("Las IPs deben estar en formato xxx.xxx.xxx.xxx"))
        except:
            raise UserError(_("Formato de IP inválido"))
        
        # Parsear puertos
        try:
            puertos_lista = [int(p.strip()) for p in self.puertos.split(',') if p.strip()]
        except:
            raise UserError(_("Los puertos deben ser números separados por comas"))
        
        # Llamar al método de detección en el modelo de impresora
        impresoras_detectadas = self.env['ae360.impresora'].action_detectar_impresoras_red(
            ip_inicio=self.rango_ip_inicio,
            ip_fin=self.rango_ip_fin,
            puertos=puertos_lista,
            timeout=self.timeout,
            empresa_id=self.empresa_id.id
        )
        
        if impresoras_detectadas:
            return {
                'type': 'ir.actions.act_window',
                'name': _('Impresoras Detectadas'),
                'res_model': 'ae360.impresora',
                'view_mode': 'tree,form',
                'domain': [('id', 'in', impresoras_detectadas.ids)],
                'context': {'create': False},
                'target': 'current',
            }
        else:
            raise UserError(_("No se encontraron impresoras en el rango especificado"))