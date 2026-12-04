# Copyright 2026 KMEE
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from odoo.addons.l10n_br_hr_sst.models.sst_dominios import COD_AGENTE_NOCIVO_AUSENCIA

# agNoc/tpAval: 1 - quantitative criterion, 2 - qualitative criterion.
TP_AVAL_QUANTITATIVO = "1"
# agNoc/limTol: required and exclusive when tpAval = 1 and codAgNoc is one of
# these (leiaute S-1.3): free silica and heat.
AGENTES_COM_LIMITE_TOLERANCIA = ("01.18.001", "02.01.014")
# agNoc/dscAgNoc: required when codAgNoc is one of these (leiaute S-1.3), with
# 1 to 100 characters.
AGENTES_COM_DESCRICAO = (
    "01.01.001",
    "01.02.001",
    "01.03.001",
    "01.04.001",
    "01.05.001",
    "01.06.001",
    "01.07.001",
    "01.08.001",
    "01.09.001",
    "01.10.001",
    "01.12.001",
    "01.13.001",
    "01.14.001",
    "01.15.001",
    "01.16.001",
    "01.17.001",
    "01.18.001",
    "05.01.001",
)
DSC_AG_NOC_MAX = 100


class ESocialS2240(models.Model):
    """S-2240 - Condições Ambientais do Trabalho, Agentes Nocivos.

    O evento é por trabalhador e tem histórico: cada mudança de risco gera um
    novo evento com nova data de início, e não a sobrescrita do anterior. É
    dele que o INSS monta o PPP eletrônico, de modo que erro aqui atinge o
    direito previdenciário do trabalhador, não só o caixa da empresa.
    """

    _name = "l10n_br.esocial.s2240"
    _inherit = "l10n_br.esocial.base.sst"
    _description = "eSocial S-2240 - Condições Ambientais do Trabalho"
    _order = "dt_ini_condicao desc, id desc"

    name = fields.Char(compute="_compute_name", store=True)
    contract_id = fields.Many2one(
        "hr.contract",
        string="Contrato",
        required=True,
        ondelete="cascade",
    )
    ambiente_id = fields.Many2one(
        "l10n_br.sst.ambiente",
        string="Ambiente",
        required=True,
    )
    laudo_id = fields.Many2one(
        "l10n_br.sst.laudo",
        string="Laudo",
        help="Laudo que originou este evento.",
    )
    dt_ini_condicao = fields.Date(
        string="Início da Condição",
        required=True,
        default=fields.Date.context_today,
    )
    dt_fim_condicao = fields.Date(
        string="Fim da Condição",
    )
    dsc_ativ_des = fields.Text(
        string="Descrição das Atividades",
        required=True,
    )
    risco_ids = fields.Many2many(
        "l10n_br.sst.risco",
        string="Fatores de Risco",
        required=True,
    )
    responsavel_ids = fields.Many2many(
        "l10n_br.sst.responsavel",
        string="Responsáveis pelos Registros Ambientais",
        required=True,
    )
    obs_compl = fields.Text(string="Observação Complementar")

    @api.depends("employee_id", "dt_ini_condicao")
    def _compute_name(self):
        for rec in self:
            partes = [
                rec.employee_id.name,
                rec.dt_ini_condicao and str(rec.dt_ini_condicao),
            ]
            rec.name = " - ".join(p for p in partes if p)

    def _get_event_type(self):
        return "S-2240"

    # ── Montagem do grupo agNoc ─────────────────────────────────────────────

    def _epis_do_risco(self, risco):
        """Entregas de EPI válidas na data da condição que cobrem o risco."""
        self.ensure_one()
        return self.employee_id._l10n_br_sst_epis_do_risco(risco, self.dt_ini_condicao)

    def _to_ag_noc(self, risco):
        """Monta um grupo agNoc a partir do fator de risco e das entregas de EPI."""
        self.ensure_one()
        dados = {"cod_ag_noc": risco.agente_nocivo_id.codigo}
        if risco.ausencia_de_risco:
            # 09.01.001 goes alone: leiaute S-1.3 forbids the epcEpi group
            # (CONDICAO_GRUPO N) and tpAval, and dscAgNoc since 2024-04-22.
            return dados
        descricao = (risco.descricao or "").strip()
        if descricao:
            dados["dsc_ag_noc"] = descricao
        dados["tp_aval"] = int(risco.tp_aval)
        if risco.tp_aval == TP_AVAL_QUANTITATIVO:
            # intConc, unMed and tecMedicao: required and exclusive when
            # tpAval = 1 (leiaute S-1.3); a qualitative evaluation sends none.
            dados["int_conc"] = f"{risco.intensidade:.4f}"
            dados["un_med"] = int(risco.un_med)
            dados["tec_medicao"] = risco.tecnica_medicao
            if risco.cod_ag_noc in AGENTES_COM_LIMITE_TOLERANCIA:
                dados["lim_tol"] = f"{risco.limite_tolerancia:.4f}"
        if risco.nr_proc_jud:
            dados["nr_proc_jud"] = risco.nr_proc_jud

        dados["utiliz_epc"] = int(risco.utiliz_epc or "0")
        if risco.utiliz_epc == "2":
            dados["efic_epc"] = risco.efic_epc or "N"

        entregas = self._epis_do_risco(risco)
        utiliz_epi = int(risco.utiliz_epi or "0")
        dados["utiliz_epi"] = utiliz_epi
        if utiliz_epi != 2:
            return dados

        dados["efic_epi"] = risco.efic_epi or "N"
        # _validar_risco already requires a delivery with CA here.
        cas = entregas.mapped("l10n_br_sst_ca_id")
        dados["epi"] = [{"doc_aval": ca.numero} for ca in cas]
        principal = cas[0]
        dados.update(
            {
                "med_protecao": principal.med_protecao or "N",
                "cond_functo": principal.cond_functo or "N",
                "uso_inint": principal.uso_inint or "N",
                "prz_valid": principal.prz_valid or "N",
                "periodic_troca": principal.periodic_troca or "N",
                "higienizacao": principal.higienizacao or "N",
            }
        )
        return dados

    # ── Validações antes do envio (RS-17) ───────────────────────────────────

    def _validar_antes_do_envio(self):
        """Reproduz as regras do S-2240 que só apareceriam na rejeição.

        Descobrir a inconsistência no retorno do eSocial custa o prazo do dia
        15; por isso as mesmas regras rodam aqui, antes de gerar o XML.
        """
        for rec in self:
            if not rec.risco_ids:
                raise UserError(
                    _(
                        "S-2240 de %(nome)s: informe ao menos um fator de "
                        "risco. Ausência de exposição se declara com o código "
                        "%(codigo)s, e não com a omissão do grupo."
                    )
                    % {
                        "nome": rec.employee_id.name,
                        "codigo": COD_AGENTE_NOCIVO_AUSENCIA,
                    }
                )
            if not rec.responsavel_ids:
                raise UserError(
                    _(
                        "S-2240 de %(nome)s: o responsável pelos registros "
                        "ambientais é obrigatório."
                    )
                    % {"nome": rec.employee_id.name}
                )
            if len(rec.risco_ids) > 1 and any(
                risco.ausencia_de_risco for risco in rec.risco_ids
            ):
                raise UserError(
                    _(
                        "S-2240 de %(nome)s: o código de ausência de agente "
                        "nocivo não convive com outros fatores de risco no "
                        "mesmo evento."
                    )
                    % {"nome": rec.employee_id.name}
                )
            for risco in rec.risco_ids:
                rec._validar_risco(risco)

    def _validar_risco(self, risco):
        self.ensure_one()
        nome = self.employee_id.name
        agente = risco.agente_nocivo_id.name
        if risco.ausencia_de_risco:
            # EPC and EPI as "not applicable" is already enforced by the risk
            # factor constraint (_check_ausencia_de_risco).
            return
        # agNoc/tpAval: required and exclusive when codAgNoc is not 09.01.001
        # (leiaute S-1.3).
        if not risco.tp_aval:
            raise UserError(
                _(
                    "S-2240 de %(nome)s, agente %(agente)s: informe o tipo de "
                    "avaliação (quantitativo ou qualitativo) no fator de risco."
                )
                % {"nome": nome, "agente": agente}
            )
        # agNoc/dscAgNoc: required for the agents of AGENTES_COM_DESCRICAO,
        # 1 to 100 characters (leiaute S-1.3).
        descricao = (risco.descricao or "").strip()
        if risco.cod_ag_noc in AGENTES_COM_DESCRICAO and not descricao:
            raise UserError(
                _(
                    "S-2240 de %(nome)s, agente %(agente)s: informe a descrição "
                    "do agente nocivo no fator de risco. O eSocial a exige para "
                    "este agente."
                )
                % {"nome": nome, "agente": agente}
            )
        if len(descricao) > DSC_AG_NOC_MAX:
            raise UserError(
                _(
                    "S-2240 de %(nome)s, agente %(agente)s: a descrição do "
                    "agente nocivo tem %(tamanho)s caracteres; o eSocial aceita "
                    "até %(maximo)s."
                )
                % {
                    "nome": nome,
                    "agente": agente,
                    "tamanho": len(descricao),
                    "maximo": DSC_AG_NOC_MAX,
                }
            )
        if risco.tp_aval == TP_AVAL_QUANTITATIVO:
            # agNoc/intConc, unMed and tecMedicao: required when tpAval = 1.
            faltando = []
            if not risco.intensidade:
                faltando.append(_("intensidade ou concentração (intConc)"))
            if not risco.un_med:
                faltando.append(_("unidade de medida (unMed)"))
            if not risco.tecnica_medicao:
                faltando.append(_("técnica de medição (tecMedicao)"))
            if (
                risco.cod_ag_noc in AGENTES_COM_LIMITE_TOLERANCIA
                and not risco.limite_tolerancia
            ):
                faltando.append(_("limite de tolerância (limTol)"))
            if faltando:
                raise UserError(
                    _(
                        "S-2240 de %(nome)s, agente %(agente)s: a avaliação "
                        "quantitativa exige %(campos)s no fator de risco."
                    )
                    % {"nome": nome, "agente": agente, "campos": ", ".join(faltando)}
                )
        if risco.utiliz_epc == "2" and not risco.efic_epc:
            raise UserError(
                _(
                    "S-2240 de %(nome)s, agente %(agente)s: informe se o EPC "
                    "implementado é eficaz."
                )
                % {"nome": nome, "agente": agente}
            )
        if risco.utiliz_epi != "2":
            return
        if not risco.efic_epi:
            raise UserError(
                _(
                    "S-2240 de %(nome)s, agente %(agente)s: informe se o EPI "
                    "utilizado é eficaz."
                )
                % {"nome": nome, "agente": agente}
            )
        entregas = self._epis_do_risco(risco)
        if not entregas.mapped("l10n_br_sst_ca_id"):
            raise UserError(
                _(
                    "S-2240 de %(nome)s, agente %(agente)s: o evento declara "
                    "uso de EPI, mas não há entrega válida com Certificado de "
                    "Aprovação em %(data)s. Registre a entrega ou corrija a "
                    "utilização de EPI no fator de risco."
                )
                % {
                    "nome": nome,
                    "agente": agente,
                    "data": self.dt_ini_condicao,
                }
            )

    def action_validar(self):
        self._validar_antes_do_envio()
        return True

    def action_gerar_evento(self):
        self._validar_antes_do_envio()
        return super().action_gerar_evento()

    def _to_esociallib_dict(self):
        self.ensure_one()
        self._validar_antes_do_envio()
        dados = self._get_dados_comuns()
        dados.update(
            {
                "dt_ini_condicao": str(self.dt_ini_condicao),
                "info_amb": [self.ambiente_id._to_info_amb()],
                "dsc_ativ_des": self.dsc_ativ_des,
                "ag_noc": [self._to_ag_noc(risco) for risco in self.risco_ids],
                "resp_reg": [resp._to_resp_reg() for resp in self.responsavel_ids],
            }
        )
        if self.dt_fim_condicao:
            dados["dt_fim_condicao"] = str(self.dt_fim_condicao)
        if self.obs_compl:
            dados["obs_compl"] = self.obs_compl
        return dados

    # ── Geração a partir do contrato e em massa ─────────────────────────────

    @api.model
    def gerar_para_contrato(self, contract, data=None, laudo=None):
        """Cria o S-2240 de um contrato a partir dos riscos vigentes.

        Args:
            contract: recordset de ``hr.contract`` (um registro).
            data: data de início da condição; ``None`` usa hoje.
            laudo: laudo de origem, quando a geração parte dele.

        Returns:
            O intermediário criado, ou recordset vazio quando o contrato não
            tem ambiente ou não tem risco vigente.
        """
        contract.ensure_one()
        data = fields.Date.to_date(data) or fields.Date.context_today(contract)
        riscos = contract._l10n_br_sst_riscos_vigentes(data)
        if not contract.l10n_br_sst_ambiente_id or not riscos:
            return self.browse()
        responsaveis = riscos.mapped("laudo_id.responsavel_id")
        if not responsaveis and laudo:
            responsaveis = laudo.responsavel_id
        return self.create(
            {
                "company_id": contract.company_id.id,
                "employee_id": contract.employee_id.id,
                "contract_id": contract.id,
                "ambiente_id": contract.l10n_br_sst_ambiente_id.id,
                "laudo_id": laudo.id if laudo else riscos[:1].laudo_id.id,
                "dt_ini_condicao": data,
                "dsc_ativ_des": contract._l10n_br_sst_descricao_atividade(),
                "risco_ids": [(6, 0, riscos.ids)],
                "responsavel_ids": [(6, 0, responsaveis.ids)],
            }
        )

    @api.model
    def gerar_em_massa(self, contracts, data=None, laudo=None):
        """Gera o S-2240 de vários contratos, pulando quem já tem evento igual.

        Alterar o laudo de um ambiente afeta todos os trabalhadores dele, e é
        esse o caso de uso real: um evento por trabalhador, com a mesma data de
        início da nova condição.
        """
        criados = self.browse()
        data = fields.Date.to_date(data) or fields.Date.context_today(self)
        for contract in contracts:
            existente = self.search_count(
                [
                    ("contract_id", "=", contract.id),
                    ("dt_ini_condicao", "=", data),
                ]
            )
            if existente:
                continue
            criados |= self.gerar_para_contrato(contract, data=data, laudo=laudo)
        return criados
