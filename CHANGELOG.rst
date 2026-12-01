===========================
dateo.testudo Release Notes
===========================

.. contents:: Topics

v0.1.0
======

Minor Changes
-------------

- Modules for Testudo's AAA and NAC kinds, with an ``_info`` module each: ``ldap_directory``, ``oidc_provider``, ``saml_provider``, ``radius_server``, ``radius_client``, ``tacacs_server``, ``nac_endpoint``, ``nac_policy``, ``nac_role``, ``nac_scope``, ``captive_portal`` and ``voucher_batch``. There is no ``radius_accounting`` module: Testudo refuses new accounting listeners, and accounting comes in through a ``radius_client`` with ``accounting_only`` (https://github.com/dateo/dateo.testudo/issues/8).
- Modules for Testudo's identity and access kinds, with an ``_info`` module each: ``role``, ``group``, ``user``, ``access_resource`` and ``access_policy``. There is no ``api_token`` module, because Testudo does not let an API token create tokens (https://github.com/dateo/dateo.testudo/issues/8).
- Modules for Testudo's infrastructure kinds, with an ``_info`` module each: ``snmp_agent``, ``snmp_user``, ``scan_schedule``, ``log_export``, ``firmware_baseline``, ``device_class``, ``device_merge``, ``wireless_controller`` and ``fence_device``. ``snmp_profile``, ``network_device`` and ``infra_discovery`` follow once Testudo can update and delete SNMP profiles (https://github.com/noahzmr/testudo/issues/46) (https://github.com/dateo/dateo.testudo/issues/8).
- Modules for Testudo's load balancer and certificate authorities, with an ``_info`` module each: ``lb_backend_pool``, ``lb_service``, ``lb_router``, ``middleware`` and ``certificate_authority`` (https://github.com/dateo/dateo.testudo/issues/8).
- Modules for Testudo's network services, with an ``_info`` module each: ``dhcp_scope``, ``dns_resolver``, ``dns_record``, ``ntp_service`` and ``router_advert`` (https://github.com/dateo/dateo.testudo/issues/8).
- Modules for Testudo's routing and WAN kinds, with an ``_info`` module each: ``bgp_neighbor``, ``ospf_area``, ``path_policy``, ``dhcp_relay``, ``dhcpv6_client``, ``pppoe``, ``dynamic_dns``, ``xdp_filter`` and ``app_rule`` (https://github.com/dateo/dateo.testudo/issues/8).
- Modules for Testudo's security and intelligence kinds, with an ``_info`` module each: ``ips_policy``, ``ips_rule_source``, ``intel_source``, ``check_exception``, ``policy_set`` and ``policy_set_instance`` (https://github.com/dateo/dateo.testudo/issues/8).
- Modules for Testudo's settings kinds, with an ``_info`` module each: ``rollout_policy``, ``node_settings``, ``access_settings``, ``nac_settings`` and ``ai_endpoint`` (https://github.com/dateo/dateo.testudo/issues/8).
- Modules for WireGuard and IPsec, with an ``_info`` module each: ``wg_tunnel``, ``wg_peer`` and ``ipsec_tunnel``. A new WireGuard tunnel gets its key pair from Testudo (``POST /api/v1/wg/tunnel-key``); the private key never passes through Ansible (https://github.com/dateo/dateo.testudo/issues/8).
- Modules for kinds with personal fields (such as ``user``) fail rather than compare or clear fields that Testudo withholds from a token without ``view.personal`` (``Testudo-Withheld``) (https://github.com/dateo/dateo.testudo/issues/8).
- Modules for the firewall and NAT kinds of Testudo, with an ``_info`` module each: ``service``, ``service_group``, ``host``, ``host_group``, ``geo_region``, ``nat_rule`` and ``firewall_policy`` (https://github.com/dateo/dateo.testudo/issues/8).
- Modules for the network kinds of Testudo, with an ``_info`` module each: ``interface``, ``vlan``, ``bond``, ``bridge``, ``route``, ``policy_route``, ``vrf`` and ``gateway`` (https://github.com/dateo/dateo.testudo/issues/8).
- ``site_info``, ``cluster_node_info``, ``ha_pair_info``, ``fabric_info`` and ``data_defaults_info`` - cluster membership, failover and data defaults are read-only: a wrong run would change who belongs to the cluster or who takes over, so there are only ``_info`` modules for them (https://github.com/dateo/dateo.testudo/issues/8).
- alias - the documentation says that Testudo refuses new aliases of type ``host``, ``network`` and ``port``, and the examples use ``fqdn`` and ``identity`` (https://github.com/dateo/dateo.testudo/issues/6).
- certificate - a module (and ``certificate_info``) for Testudo's certificates. With ``source=internal_ca`` Testudo's own authority issues it (``POST /api/v1/pki/issue``); with ``source=import`` the module hands Testudo the chain and the private key (``key_pem``, write-only, ``POST /api/v1/pki/import``); with ``source=acme`` Testudo obtains and renews it. ``source``, ``domains`` and ``chain_pem`` cannot change once the certificate exists (https://github.com/dateo/dateo.testudo/issues/8).
- credential - a module (and ``credential_info``) for the credentials other objects use, such as an IPsec tunnel's pre-shared key or a dynamic DNS token; ``value`` is write-only and set through ``PUT /api/v1/credentials/{id}/value`` (https://github.com/dateo/dateo.testudo/issues/8).
- filter_rule - ``from_addresses``, ``to_addresses`` and ``services`` are lists of terms with ``ref`` (an ID or a name), ``literal`` and ``negate``, which is how Testudo stores them, although its OpenAPI document describes ID strings (https://github.com/noahzmr/testudo/issues/39).
- filter_rule - the documentation says that Testudo creates rules disabled unless ``enabled=true`` is given, and the examples set it (https://github.com/dateo/dateo.testudo/issues/6).
- meta/runtime.yml - add the action group ``dateo.testudo.testudo`` for ``module_defaults`` (https://github.com/dateo/dateo.testudo/issues/4).
- module_utils - add the Testudo API client, the commit-confirm write path and the object diff shared by all modules (https://github.com/dateo/dateo.testudo/issues/3).
- module_utils - add the runtime of the modules generated from Testudo's OpenAPI document (https://github.com/dateo/dateo.testudo/issues/5).
- module_utils - error messages no longer repeat the field errors and references that Testudo's message already contains (https://github.com/dateo/dateo.testudo/issues/6).
- module_utils - for fields that exclude each other (``x-excluded-with``, such as ``gateway`` and ``gateway_group``), giving one clears the other on the object, so a route can move from a gateway to a gateway group in one task (https://github.com/dateo/dateo.testudo/issues/8).
- module_utils - updates send read-only secret references (such as ``key_ref``) back masked, so Testudo keeps the stored value instead of clearing it (https://github.com/dateo/dateo.testudo/issues/8).
- oidc_provider - ``client_secret`` goes to the node's secret store through ``POST /api/v1/oidc/client-secret`` when the provider is created; with ``update_secret=always`` it is stored again and the provider gets the new entry (rotation) (https://github.com/dateo/dateo.testudo/issues/8).
- testudo inventory plugin - ``dateo.testudo.testudo`` builds an inventory from Testudo's hosts and the devices of its infrastructure map. It groups them by site, zone, host group, label, tag and device class, supports ``compose``, ``groups``, ``keyed_groups`` and the inventory cache, and is read-only (https://github.com/dateo/dateo.testudo/issues/8).
- user - ``password`` sets a local user's password through ``POST /api/v1/users/{id}/password``. Testudo never returns it; the module sets it when it creates the user, and later only with ``update_secret=always`` (https://github.com/dateo/dateo.testudo/issues/8).

Bugfixes
--------

- Modules for kinds that Testudo allows only per site or node (``bond``, ``bridge``, ``vlan``, ``ipsec_tunnel``, ``dhcp_scope``, ``gateway``, ``router_advert``, ``wg_tunnel``) no longer default ``scope`` to ``global``, which Testudo refuses; creating such an object needs ``scope``, and the documentation names the allowed levels (https://github.com/dateo/dateo.testudo/issues/8).
- Numbers and booleans in maps that Testudo keeps as strings (``labels`` on every kind, a middleware's ``settings``, a dynamic DNS entry's ``custom_headers``) are sent as strings; Testudo refused them before, and ``labels: {tier: 1}`` failed (https://github.com/dateo/dateo.testudo/issues/8).
- The examples of the modules for kinds that Testudo allows only per site or node (``bond``, ``bridge``, ``vlan``, ``ipsec_tunnel``, ``dhcp_scope``, ``gateway``, ``router_advert``, ``wg_tunnel``) now give ``scope``; the ``dhcp_scope`` example reserves an address for a host without a hardware address and address of its own, which Testudo takes from the host (https://github.com/dateo/dateo.testudo/issues/8).
- user, credential - the documentation of ``password`` and ``value`` showed Ansible markup as plain text (https://github.com/dateo/dateo.testudo/issues/8).
- wg_tunnel, certificate - the ``--diff`` output of a create showed the secret store reference (``key_ref``) that Testudo returned before the create unmasked; it is masked now, and the diff shows what is created (https://github.com/dateo/dateo.testudo/issues/8).

New Plugins
-----------

Inventory
~~~~~~~~~

- dateo.testudo.testudo - Testudo hosts and discovered devices as an Ansible inventory.

New Modules
-----------

- dateo.testudo.access_policy - Manage Testudo access policies.
- dateo.testudo.access_policy_info - List Testudo access policies.
- dateo.testudo.access_resource - Manage Testudo access resources.
- dateo.testudo.access_resource_info - List Testudo access resources.
- dateo.testudo.access_settings - Manage Testudo access settings.
- dateo.testudo.access_settings_info - List Testudo access settings.
- dateo.testudo.ai_endpoint - Manage Testudo AI endpoints.
- dateo.testudo.ai_endpoint_info - List Testudo AI endpoints.
- dateo.testudo.alias - Manage Testudo aliases.
- dateo.testudo.alias_info - List Testudo aliases.
- dateo.testudo.app_rule - Manage Testudo application rules.
- dateo.testudo.app_rule_info - List Testudo application rules.
- dateo.testudo.apply - Apply Testudo change sets, or confirm or roll back the pending change.
- dateo.testudo.bgp_neighbor - Manage Testudo BGP neighbors.
- dateo.testudo.bgp_neighbor_info - List Testudo BGP neighbors.
- dateo.testudo.bond - Manage Testudo bonds.
- dateo.testudo.bond_info - List Testudo bonds.
- dateo.testudo.bridge - Manage Testudo bridges.
- dateo.testudo.bridge_info - List Testudo bridges.
- dateo.testudo.captive_portal - Manage Testudo captive portals.
- dateo.testudo.captive_portal_info - List Testudo captive portals.
- dateo.testudo.certificate - Manage Testudo certificates.
- dateo.testudo.certificate_authority - Manage Testudo certificate authorities.
- dateo.testudo.certificate_authority_info - List Testudo certificate authorities.
- dateo.testudo.certificate_info - List Testudo certificates.
- dateo.testudo.changeset - Open, inspect or discard a Testudo change set.
- dateo.testudo.check_exception - Manage Testudo check exceptions.
- dateo.testudo.check_exception_info - List Testudo check exceptions.
- dateo.testudo.cluster_node_info - List Testudo cluster nodes.
- dateo.testudo.credential - Manage Testudo credentials.
- dateo.testudo.credential_info - List Testudo credentials.
- dateo.testudo.data_defaults_info - List Testudo data defaults.
- dateo.testudo.device_class - Manage Testudo device classes.
- dateo.testudo.device_class_info - List Testudo device classes.
- dateo.testudo.device_merge - Manage Testudo device merges.
- dateo.testudo.device_merge_info - List Testudo device merges.
- dateo.testudo.dhcp_relay - Manage Testudo DHCP relays.
- dateo.testudo.dhcp_relay_info - List Testudo DHCP relays.
- dateo.testudo.dhcp_scope - Manage Testudo DHCP scopes.
- dateo.testudo.dhcp_scope_info - List Testudo DHCP scopes.
- dateo.testudo.dhcpv6_client - Manage Testudo DHCPv6 clients.
- dateo.testudo.dhcpv6_client_info - List Testudo DHCPv6 clients.
- dateo.testudo.dns_record - Manage Testudo DNS records.
- dateo.testudo.dns_record_info - List Testudo DNS records.
- dateo.testudo.dns_resolver - Manage Testudo DNS resolvers.
- dateo.testudo.dns_resolver_info - List Testudo DNS resolvers.
- dateo.testudo.dynamic_dns - Manage Testudo dynamic DNS entries.
- dateo.testudo.dynamic_dns_info - List Testudo dynamic DNS entries.
- dateo.testudo.fabric_info - List Testudo fabrics.
- dateo.testudo.fence_device - Manage Testudo fence devices.
- dateo.testudo.fence_device_info - List Testudo fence devices.
- dateo.testudo.filter_rule - Manage Testudo filter rules.
- dateo.testudo.filter_rule_info - List Testudo filter rules.
- dateo.testudo.firewall_policy - Manage Testudo firewall policies.
- dateo.testudo.firewall_policy_info - List Testudo firewall policies.
- dateo.testudo.firmware_baseline - Manage Testudo firmware baselines.
- dateo.testudo.firmware_baseline_info - List Testudo firmware baselines.
- dateo.testudo.gateway - Manage Testudo gateways.
- dateo.testudo.gateway_info - List Testudo gateways.
- dateo.testudo.geo_region - Manage Testudo geo regions.
- dateo.testudo.geo_region_info - List Testudo geo regions.
- dateo.testudo.group - Manage Testudo groups.
- dateo.testudo.group_info - List Testudo groups.
- dateo.testudo.ha_pair_info - List Testudo HA pairs.
- dateo.testudo.host - Manage Testudo hosts.
- dateo.testudo.host_group - Manage Testudo host groups.
- dateo.testudo.host_group_info - List Testudo host groups.
- dateo.testudo.host_info - List Testudo hosts.
- dateo.testudo.intel_source - Manage Testudo intel sources.
- dateo.testudo.intel_source_info - List Testudo intel sources.
- dateo.testudo.interface - Manage Testudo interfaces.
- dateo.testudo.interface_info - List Testudo interfaces.
- dateo.testudo.ips_policy - Manage Testudo IPS policies.
- dateo.testudo.ips_policy_info - List Testudo IPS policies.
- dateo.testudo.ips_rule_source - Manage Testudo IPS rule sources.
- dateo.testudo.ips_rule_source_info - List Testudo IPS rule sources.
- dateo.testudo.ipsec_tunnel - Manage Testudo IPsec tunnels.
- dateo.testudo.ipsec_tunnel_info - List Testudo IPsec tunnels.
- dateo.testudo.lb_backend_pool - Manage Testudo load balancer backend pools.
- dateo.testudo.lb_backend_pool_info - List Testudo load balancer backend pools.
- dateo.testudo.lb_router - Manage Testudo load balancer routers.
- dateo.testudo.lb_router_info - List Testudo load balancer routers.
- dateo.testudo.lb_service - Manage Testudo load balancer services.
- dateo.testudo.lb_service_info - List Testudo load balancer services.
- dateo.testudo.ldap_directory - Manage Testudo LDAP directories.
- dateo.testudo.ldap_directory_info - List Testudo LDAP directories.
- dateo.testudo.log_export - Manage Testudo log exports.
- dateo.testudo.log_export_info - List Testudo log exports.
- dateo.testudo.middleware - Manage Testudo load balancer middlewares.
- dateo.testudo.middleware_info - List Testudo load balancer middlewares.
- dateo.testudo.nac_endpoint - Manage Testudo NAC endpoints.
- dateo.testudo.nac_endpoint_info - List Testudo NAC endpoints.
- dateo.testudo.nac_policy - Manage Testudo NAC policies.
- dateo.testudo.nac_policy_info - List Testudo NAC policies.
- dateo.testudo.nac_role - Manage Testudo NAC roles.
- dateo.testudo.nac_role_info - List Testudo NAC roles.
- dateo.testudo.nac_scope - Manage Testudo NAC scopes.
- dateo.testudo.nac_scope_info - List Testudo NAC scopes.
- dateo.testudo.nac_settings - Manage Testudo NAC settings.
- dateo.testudo.nac_settings_info - List Testudo NAC settings.
- dateo.testudo.nat_rule - Manage Testudo NAT rules.
- dateo.testudo.nat_rule_info - List Testudo NAT rules.
- dateo.testudo.node_settings - Manage Testudo node settings.
- dateo.testudo.node_settings_info - List Testudo node settings.
- dateo.testudo.ntp_service - Manage Testudo NTP services.
- dateo.testudo.ntp_service_info - List Testudo NTP services.
- dateo.testudo.oidc_provider - Manage Testudo OIDC identity providers.
- dateo.testudo.oidc_provider_info - List Testudo OIDC identity providers.
- dateo.testudo.ospf_area - Manage Testudo OSPF areas.
- dateo.testudo.ospf_area_info - List Testudo OSPF areas.
- dateo.testudo.path_policy - Manage Testudo path policies.
- dateo.testudo.path_policy_info - List Testudo path policies.
- dateo.testudo.policy_route - Manage Testudo policy routes.
- dateo.testudo.policy_route_info - List Testudo policy routes.
- dateo.testudo.policy_set - Manage Testudo policy sets.
- dateo.testudo.policy_set_info - List Testudo policy sets.
- dateo.testudo.policy_set_instance - Manage Testudo policy set instances.
- dateo.testudo.policy_set_instance_info - List Testudo policy set instances.
- dateo.testudo.pppoe - Manage Testudo PPPoE links.
- dateo.testudo.pppoe_info - List Testudo PPPoE links.
- dateo.testudo.radius_client - Manage Testudo RADIUS clients.
- dateo.testudo.radius_client_info - List Testudo RADIUS clients.
- dateo.testudo.radius_server - Manage Testudo RADIUS servers.
- dateo.testudo.radius_server_info - List Testudo RADIUS servers.
- dateo.testudo.role - Manage Testudo roles.
- dateo.testudo.role_info - List Testudo roles.
- dateo.testudo.rollout_policy - Manage Testudo rollout policies.
- dateo.testudo.rollout_policy_info - List Testudo rollout policies.
- dateo.testudo.route - Manage Testudo routes.
- dateo.testudo.route_info - List Testudo routes.
- dateo.testudo.router_advert - Manage Testudo router advertisements.
- dateo.testudo.router_advert_info - List Testudo router advertisements.
- dateo.testudo.saml_provider - Manage Testudo SAML identity providers.
- dateo.testudo.saml_provider_info - List Testudo SAML identity providers.
- dateo.testudo.scan_schedule - Manage Testudo scan schedules.
- dateo.testudo.scan_schedule_info - List Testudo scan schedules.
- dateo.testudo.service - Manage Testudo services.
- dateo.testudo.service_group - Manage Testudo service groups.
- dateo.testudo.service_group_info - List Testudo service groups.
- dateo.testudo.service_info - List Testudo services.
- dateo.testudo.site_info - List Testudo sites.
- dateo.testudo.snmp_agent - Manage Testudo SNMP agents.
- dateo.testudo.snmp_agent_info - List Testudo SNMP agents.
- dateo.testudo.snmp_user - Manage Testudo SNMP users.
- dateo.testudo.snmp_user_info - List Testudo SNMP users.
- dateo.testudo.tacacs_server - Manage Testudo TACACS+ servers.
- dateo.testudo.tacacs_server_info - List Testudo TACACS+ servers.
- dateo.testudo.user - Manage Testudo users.
- dateo.testudo.user_info - List Testudo users.
- dateo.testudo.vlan - Manage Testudo VLANs.
- dateo.testudo.vlan_info - List Testudo VLANs.
- dateo.testudo.voucher_batch - Manage Testudo voucher batches.
- dateo.testudo.voucher_batch_info - List Testudo voucher batches.
- dateo.testudo.vrf - Manage Testudo VRFs.
- dateo.testudo.vrf_info - List Testudo VRFs.
- dateo.testudo.wg_peer - Manage Testudo WireGuard peers.
- dateo.testudo.wg_peer_info - List Testudo WireGuard peers.
- dateo.testudo.wg_tunnel - Manage Testudo WireGuard tunnels.
- dateo.testudo.wg_tunnel_info - List Testudo WireGuard tunnels.
- dateo.testudo.wireless_controller - Manage Testudo wireless controllers.
- dateo.testudo.wireless_controller_info - List Testudo wireless controllers.
- dateo.testudo.xdp_filter - Manage Testudo XDP filters.
- dateo.testudo.xdp_filter_info - List Testudo XDP filters.
- dateo.testudo.zone - Manage Testudo zones.
- dateo.testudo.zone_info - List Testudo zones.
