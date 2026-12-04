- **Conferir a assinatura do AEJ com certificado ICP-Brasil real.** O `.p7s`
  sai no padrão CAdES, destacado, com os atributos assinados que a política
  AD-RB da ICP-Brasil exige (PA_AD_RB_v2_4: `contentType`, `messageDigest`,
  `signing-certificate-v2` e o identificador da política). Os testes assinam
  com certificado gerado na hora e conferem a estrutura e a assinatura; a
  cadeia ICP-Brasil e a aceitação pelo Verificador de Conformidade do ITI
  (https://verificador.iti.gov.br) só se confirmam com um A1 real.
