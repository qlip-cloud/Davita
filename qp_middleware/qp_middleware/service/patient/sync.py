import frappe
import json
import requests
import unicodedata

from frappe.utils import now, add_to_date
from qp_middleware.qp_middleware.service.util.sync import get_response, persist

#URL = "https://api.businesscentral.dynamics.com/v2.0/a1af66a5-d7b4-43a1-9663-3f02fecf8060/MIDDLEWARE/ODataV4/Company(%27DAVITA%27)/ListadoPacientesDavita"

@frappe.whitelist()
def handler(setup_list_code):

    active_log = frappe.db.get_value(
        "qp_md_PatientSyncLog",
        {
            "is_background": 1,
            "operation": "Import",
            "modified": [">", add_to_date(now(), hours=-2)]
        },
        "name"
    )

    if active_log:

        return {
            "status": 202,
            "msg": "Ya hay una importacion de pacientes en proceso. Consulte el qp_md_PatientSyncLog: {}".format(active_log)
        }

    sync_log = frappe.new_doc("qp_md_PatientSyncLog")

    sync_log.operation = "Import"

    sync_log.setup = setup_list_code

    sync_log.triggered_by = frappe.session.user

    sync_log.is_background = True

    sync_log.insert()

    frappe.db.commit()

    try:

        frappe.enqueue(
            sync,
            queue='background',
            is_async=True,
            job_name="import patient: " + sync_log.name,
            timeout=5400,
            sync_log_name=sync_log.name,
            setup_list_code=setup_list_code
        )

    except Exception:

        sync_log.error = frappe.get_traceback()

        sync_log.is_background = False

        sync_log.end_date = now()

        sync_log.save()

        frappe.db.commit()

        frappe.log_error(message=frappe.get_traceback(), title="Error encolando importacion de pacientes: " + setup_list_code)

        return {
            "status": 500,
            "msg": "No se pudo encolar la importacion de pacientes"
        }

    return {
        "status": 202,
        "msg": "La importacion se ejecutara en segundo plano. Consulte el qp_md_PatientSyncLog: {}".format(sync_log.name)
    }

def sync(sync_log_name, setup_list_code):

    sync_log = frappe.get_doc("qp_md_PatientSyncLog", sync_log_name)

    try:

        sync_log.start_date = now()

        sync_log.save()

        frappe.db.commit()

        total, total_created, total_repeat, errors, total_error = import_patients(setup_list_code)

        sync_log.total = total

        sync_log.patient_created = total_created

        sync_log.patient_repeated = total_repeat

        sync_log.patient_error = total_error

        sync_log.error = errors

    except Exception:

        sync_log.error = frappe.get_traceback()

        frappe.log_error(message=frappe.get_traceback(), title="Error importando pacientes desde BC: " + setup_list_code)

    finally:

        sync_log.is_background = False

        sync_log.end_date = now()

        sync_log.save()

        frappe.db.commit()

def import_patients(setup_list_code):

    response_json = get_response("list_patient", setup_list_code = setup_list_code)

    values = []

    tipos_identificaciones = frappe.get_list("qp_md_TipoIdentificacion", fields = ["description", "code"])

    format_tipos_Identificaciones = {}

    for tipo_identificaciones  in tipos_identificaciones:

        format_tipos_Identificaciones.update({tipo_identificaciones.get("description"): tipo_identificaciones.get("code")})
    
    list_group_code = frappe.db.get_list('qp_md_Patient', pluck='group_code')

    error_group = []

    new_group_code = set()

    total_repeat = 0

    total_error = 0

    for iter in response_json["value"]:

        raw_ni = str(iter.get("numeroIdentificacion", ""))
        numero_identificacion = "".join(c for c in raw_ni if unicodedata.category(c) != "Cf")

        tipo_identificacion = format_tipos_Identificaciones.get(iter['tipoIdentificacion'])
        
        if tipo_identificacion:
            
            if iter['tipoUsuario']:

                dimension = str(tipo_identificacion + numero_identificacion).upper()
                
                group_code = str(dimension + '_' + iter['tipoUsuario'][0]).upper()
            
                if not group_code in list_group_code and not group_code in new_group_code:

                    values.append((group_code, tipo_identificacion, iter['tipoIdentificacion'], numero_identificacion, iter['primerNombre'], iter['segundoNombre'], iter['primerApellido'],
                        iter['segundoApellido'], iter['numeroTelefonico'], iter['correoElectronico'],iter['idPlan'], iter['tipoUsuario'][0], iter['tipoUsuario'], "Import", True, group_code, dimension, iter.get('fechaNacimiento', ""), iter.get('paisOrigen', ""), iter.get('paisResidencia', ""), iter.get('Municipio', ""), iter.get('zonaTerritorial', ""), now(), now(), 'Administrator', 'Administrator'))

                    new_group_code.add(group_code)

                else:

                    total_repeat += 1

                #else:

                    #values.append((group_code, tipo_identificacion, iter.get('Municipio', ""), iter.get('zonaTerritorial', ""), now(), now(), 'Administrator', 'Administrator'))
        
        else:

            error_group.append(iter['tipoIdentificacion'])

            total_error += 1


    if values:

        table = "tabqp_md_Patient"

        fields = "(name, tipo_identificacion, nombre_identificacion, numero_identificacion, primer_nombre, segundo_nombre, primer_apellido, segundo_apellido, numero_telefonico, correo_electronico, id_plan, tipo_usuario, nombre_usuario,origin, is_sync, group_code, dimension, birthdate, country_origin, country_residence, municipality, territorial_zone, creation, modified, modified_by, owner)"
        
        persist(table, fields, values)

    error = ""

    if error_group:

        error_group = list(set(error_group))

        error = "Estos tipos de identificacion no esta configurado: {}".format(str(error_group).replace("[", "").replace("]", ""))

    return len(response_json["value"]), len(values), total_repeat, error, total_error
