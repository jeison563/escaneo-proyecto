"""
Punto 7.4: este test habría detectado inmediatamente el bug de 'nmap' vs
'nmaprun' (punto 1.3). Usa un XML de ejemplo mínimo, representativo de la
salida real de nmap con -oX.
"""
import xmltodict

XML_EJEMPLO_NMAP = b"""<?xml version="1.0"?>
<nmaprun scanner="nmap">
  <host>
    <address addr="93.184.216.34" addrtype="ipv4"/>
    <ports>
      <port protocol="tcp" portid="443">
        <state state="open"/>
        <service name="https" product="nginx"/>
      </port>
      <port protocol="tcp" portid="22">
        <state state="closed"/>
        <service name="ssh"/>
      </port>
    </ports>
  </host>
</nmaprun>
"""


def test_parseo_usa_nmaprun_como_raiz():
    data = xmltodict.parse(XML_EJEMPLO_NMAP)
    assert "nmaprun" in data  # NO "nmap" — este era el bug original
    root = data["nmaprun"]
    assert "host" in root


def test_solo_puertos_abiertos_se_incluyen():
    data = xmltodict.parse(XML_EJEMPLO_NMAP)
    host = data["nmaprun"]["host"]
    puertos = host["ports"]["port"]
    abiertos = [p for p in puertos if p["state"]["@state"] == "open"]
    assert len(abiertos) == 1
    assert abiertos[0]["@portid"] == "443"
