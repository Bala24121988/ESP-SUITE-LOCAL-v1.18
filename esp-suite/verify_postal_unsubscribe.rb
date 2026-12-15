# Verify the installed Postal DKIM implementation with a disposable identity.
# Run via Ruby in the pinned, network-disabled Postal image.

require 'openssl'
require 'digest'
require 'base64'
require '/opt/postal/app/app/lib/dkim_header'

key = OpenSSL::PKey::RSA.generate(2048)
domain = Struct.new(:name, :dkim_status, :dkim_key, :dkim_identifier)
               .new('sender.example.test', 'OK', key, 'fixture')
headers = {
  'From' => 'sender@sender.example.test',
  'To' => 'reader@recipient.example.test',
  'Subject' => 'One-click signing fixture',
  'List-Unsubscribe' => '<https://sender.example.test/unsubscribe/example-fixture>',
  'List-Unsubscribe-Post' => 'List-Unsubscribe=One-Click'
}
body = "Synthetic campaign fixture.\r\n"
raw = headers.map { |name, value| "#{name}: #{value}" }.join("\r\n") + "\r\n\r\n" + body
signed = DKIMHeader.new(domain, raw).dkim_header.gsub(/\r\n[ \t]+/, ' ')
unsigned, signature = signed.split(/\bb=/, 2)
fields = unsigned.delete_prefix('DKIM-Signature: ').split(';').map(&:strip)
coverage = fields.find { |value| value.start_with?('h=') }.delete_prefix('h=').split(':')
raise 'The signing order or one-click headers changed' unless coverage == headers.keys.map(&:downcase)
hash = fields.find { |value| value.start_with?('bh=') }.delete_prefix('bh=')
raise 'Body hash differs' unless hash == Base64.strict_encode64(Digest::SHA256.digest(body))

canonical = headers.map { |name, value| "#{name.downcase}:#{value}" }
canonical << "dkim-signature:#{unsigned.delete_prefix('DKIM-Signature: ')}b="
bytes = Base64.strict_decode64(signature.delete(" \t"))
raise 'Signature did not verify over canonical headers' unless key.public_key.verify(
  OpenSSL::Digest.new('SHA256'), bytes, canonical.join("\r\n")
)
canonical[4] = 'list-unsubscribe-post:List-Unsubscribe=Other'
raise 'Changed unsubscribe policy was not detected' if key.public_key.verify(
  OpenSSL::Digest.new('SHA256'), bytes, canonical.join("\r\n")
)

puts 'PASS: the installed Postal image signs both unsubscribe headers and rejects a changed header'
