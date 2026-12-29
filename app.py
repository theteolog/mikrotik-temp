import os
import asyncio
import concurrent.futures
from flask import Flask, jsonify
from pysnmp.hlapi.v3arch.asyncio import (
    SnmpEngine,
    CommunityData,
    UdpTransportTarget,
    ContextData,
    ObjectType,
    ObjectIdentity,
    bulk_walk_cmd,
)

app = Flask(__name__)

ROUTER_IP = os.getenv("ROUTER_IP", "192.168.88.1")
SNMP_COMMUNITY = os.getenv("SNMP_COMMUNITY", "public")
SNMP_PORT = int(os.getenv("SNMP_PORT", "161"))
APP_PORT = int(os.getenv("PORT", "5000"))

HEALTH_TABLE_OID = "1.3.6.1.4.1.14988.1.1.3.100.1"


async def get_cpu_temp():
    engine = SnmpEngine()
    community = CommunityData(SNMP_COMMUNITY, mpModel=0)
    target = await UdpTransportTarget.create(
        (ROUTER_IP, SNMP_PORT), timeout=2, retries=1
    )
    context = ContextData()

    names = {}
    values = {}

    async for errorIndication, errorStatus, errorIndex, varBinds in bulk_walk_cmd(
        engine, community, target, context,
        0, 25,
        ObjectType(ObjectIdentity(HEALTH_TABLE_OID)),
    ):
        if errorIndication or errorStatus:
            engine.close_dispatcher()
            return None

        # Проверяем, не вышли ли мы за пределы поддерева
        out_of_subtree = False
        for varBind in varBinds:
            oid = str(varBind[0].get_oid())
            if not oid.startswith(HEALTH_TABLE_OID + "."):
                out_of_subtree = True
                break
            val = str(varBind[1])
            parts = oid.split(".")
            if len(parts) >= 3:
                column = parts[-2]
                index = parts[-1]
                if column == "2":
                    names[index] = val
                elif column == "3":
                    values[index] = val

        if out_of_subtree:
            break

    engine.close_dispatcher()

    for index, name in names.items():
        if name.lower() == "cpu-temperature":
            raw = values.get(index)
            if raw and raw.lstrip("-").isdigit():
                return int(raw)
    return None


@app.route("/cpu-temp")
def cpu_temp():
    with concurrent.futures.ThreadPoolExecutor() as executor:
        future = executor.submit(asyncio.run, get_cpu_temp())
        temp = future.result()
    if temp is None:
        return jsonify({"cpu_temp": None, "error": "sensor not available"}), 503
    return jsonify({"cpu_temp": temp})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=APP_PORT)
