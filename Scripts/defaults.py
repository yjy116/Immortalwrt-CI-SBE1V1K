"""Change only pristine defaults; sysupgrade keeps the user's saved UCI config."""

from pathlib import Path

LAN_IP = "192.168.70.1"
HOSTNAME = "SBE1V1K"
THEME = "vantage"

# User-approved defaults for this US indoor deployment and public images.
# These apply only to newly detected interfaces, never saved wireless UCI.
WIFI_COUNTRY = "US"
WIFI_KEY = "77915558"
WIFI_SSID = "'SBE1V1K-' + uc(band_name)"
WIFI_CHANNEL = "({ '2g': '1', '5g': '36', '6g': '5' })[lc(band_name)]"
WIFI_HTMODE = "lc(band_name) == '2g' ? 'EHT20' : 'EHT80'"
WIFI_ENCRYPTION = "lc(band_name) == '6g' ? 'sae+ccmp' : 'sae-mixed+ccmp'"
WIFI_PMF = "lc(band_name) == '6g' ? '2' : '1'"
WIFI_SAE_PWE = "lc(band_name) == '6g' ? '1' : '2'"
WIFI_POWER_TYPE = "lc(band_name) == '6g' ? '0' : null"


def replace_exact(path, replacements):
    text = path.read_text(encoding="utf-8")
    for old, new in replacements:
        if text.count(old) != 1:
            raise ValueError(f"Expected one upstream default {old!r} in {path}")
        text = text.replace(old, new)
    return text


def wireless_preset_defaults(path):
    return replace_exact(path, [
        ("device: name, network: 'lan', mode: 'ap',", "device: name, network: 'lan', mode: 'ap',"),
        ("type: 'mac80211', ...id, band: lower_band, channel: '' + channel,",
         f"type: 'mac80211', ...id, band: lower_band, channel: {WIFI_CHANNEL},"),
        # Omit auto_htmode/channels: the upstream planner otherwise promotes
        # a requested width back to the PHY's maximum on automatic channels.
        ("htmode, auto_htmode, channels, country,",
         f"htmode: {WIFI_HTMODE}, country: '{WIFI_COUNTRY}', reg_power_type: {WIFI_POWER_TYPE},"),
        ("ssid: defaults?.ssid || (ap_defaults ? default_ssid(band_name, rband.default_channel ?? band.default_channel) : 'OWRT'),",
         f"ssid: {WIFI_SSID},"),
        ("encryption: defaults?.encryption || (sae ? 'sae+ccmp' : 'psk2+ccmp'),",
         f"encryption: {WIFI_ENCRYPTION},"),
        ("ieee80211w: sae ? '2' : null,",
         f"ieee80211w: {WIFI_PMF}, sae_pwe: {WIFI_SAE_PWE},"),
        ("key: defaults?.key || (ap_defaults && preset ? preset.key : '12345678'), disabled: needs_country ? '1' : '0'",
         f"key: '{WIFI_KEY}', disabled: '0'"),
    ])


def wireless_defaults(path):
    template = path.read_text(encoding="utf-8")
    if "let configured_country = provision_country || wlan.defaults?.country;" in template:
        return wireless_preset_defaults(path)
    if "set_section(iface, 'wifi-iface', {" in template:
        return replace_exact(path, [
            ("device: name, network: 'lan', mode: 'ap',", "device: name, network: 'lan', mode: 'ap',"),
            ("type: 'mac80211', ...id, band: band_name, channel: '' + channel,",
             f"type: 'mac80211', ...id, band: band_name, channel: {WIFI_CHANNEL},"),
            ("htmode, country: country || 'CN',",
             f"htmode: {WIFI_HTMODE}, country: '{WIFI_COUNTRY}', reg_power_type: {WIFI_POWER_TYPE},"),
            ("ssid: defaults?.ssid || 'OWRT',", f"ssid: {WIFI_SSID},"),
            ("encryption: defaults?.encryption || 'psk2+ccmp',",
             f"encryption: {WIFI_ENCRYPTION},"),
            ("key: defaults?.key || '12345678', disabled: '0'",
             f"key: '{WIFI_KEY}', disabled: '0', ieee80211w: {WIFI_PMF}, sae_pwe: {WIFI_SAE_PWE}"),
        ])
    return replace_exact(path, [
        ("set ${si}.network='lan'", "set ${si}.network='lan'"),
        ("set ${si}.mode='ap'", "set ${si}.mode='ap'"),
        ("set ${s}.country='${country || 'CN'}'",
         "\n".join([
             f"set ${{s}}.country='{WIFI_COUNTRY}'",
             f"set ${{s}}.channel='${{{WIFI_CHANNEL}}}'",
             f"set ${{s}}.htmode='${{{WIFI_HTMODE}}}'",
             "${lc(band_name) == '6g' ? \"set \" + s + \".reg_power_type='0'\" : ''}",
         ])),
        ("set ${si}.ssid='${defaults?.ssid || 'OWRT'}'", f"set ${{si}}.ssid='${{{WIFI_SSID}}}'"),
        ("set ${si}.encryption='${defaults?.encryption || 'psk2+ccmp'}'",
         f"set ${{si}}.encryption='${{{WIFI_ENCRYPTION}}}'"),
        ("set ${si}.key='${defaults?.key || '12345678'}'", f"set ${{si}}.key='{WIFI_KEY}'"),
        ("set ${si}.disabled='0'", "\n".join([
            "set ${si}.disabled='0'",
            f"set ${{si}}.ieee80211w='${{{WIFI_PMF}}}'",
            f"set ${{si}}.sae_pwe='${{{WIFI_SAE_PWE}}}'",
        ])),
    ])


def apply_defaults(source):
    source = Path(source)
    generator = source / "package/base-files/files/bin/config_generate"
    luci = source / "feeds/luci/modules/luci-base/root/etc/config/luci"
    wireless = source / "package/network/config/wifi-scripts/files/lib/wifi/mac80211.uc"
    generated = replace_exact(generator, [
        ('lan) ipad=${ipaddr:-"192.168.1.1"}', f'lan) ipad=${{ipaddr:-"{LAN_IP}"}}'),
        ("hostname='OWRT'", f"hostname='{HOSTNAME}'"),
    ])
    themed = replace_exact(luci, [
        ("option mediaurlbase '/luci-static/bootstrap'", f"option mediaurlbase '/luci-static/{THEME}'"),
    ])
    radio_defaults = wireless_defaults(wireless)
    generator.write_text(generated, encoding="utf-8")
    luci.write_text(themed, encoding="utf-8")
    wireless.write_text(radio_defaults, encoding="utf-8")
