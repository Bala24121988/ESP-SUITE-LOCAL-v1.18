# Executed by Rails runner inside the configured Postal container.
server = Server.find_by!(name: ENV.fetch("ESP_POSTAL_SERVER"), mode: "Live")
JSON.parse(STDIN.read).each do |name|
  begin
    domain = server.domains.find_or_initialize_by(name: name)
    if domain.new_record?
      domain.verification_method = "DNS"
      domain.incoming = false
      domain.save!
    end
    next unless domain.verification_method == "DNS"

    include_host = Postal::Config.dns.spf_include
    proof = domain.dns_verification_string
    selector = domain.dkim_record_name
    key = domain.dkim_record
    states = ["Unchecked"] * 3
    begin
      ownership = domain.verified? || domain.verify_with_dns
      states[0] = ownership ? "Verified" : "Pending"
      domain.check_dkim_record!
      selector = domain.dkim_record_name
      key = domain.dkim_record
      states[1] = domain.dkim_status
      records = domain.resolver.txt(name).grep(/\Av=spf1(?:\s|$)/i)
      mechanism = "include:#{include_host}"
      states[2] = if records.empty?
                    "Missing"
                  elsif records.one? && records.first.downcase.split.take_while { |s| !s.match?(/\A[+?~-]?all\z/) }.any? { |s| [mechanism, "+#{mechanism}"].include?(s) }
                    "OK"
                  else
                    "Invalid"
                  end
    rescue StandardError => e
      warn "Sending DNS lookup failed (#{e.class})"
    end
    puts JSON.generate({domain: name, checked: Time.now.to_i, records: [
      ["Postal ownership", name, proof, states[0]],
      ["DKIM", "#{selector}.#{name}", key, states[1]],
      ["SPF", name, "v=spf1 include:#{include_host} ~all", states[2]]
    ]})
  rescue StandardError => e
    warn "Sending DNS provisioning failed (#{e.class})"
  end
end
