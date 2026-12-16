export interface CognitoConfig {
  region: string;
  userPoolId: string;
  appClientId: string;
  domain: string;
}

export function getCognitoConfig(): CognitoConfig | null {
  const region = (import.meta.env.VITE_COGNITO_REGION as string | undefined)?.trim() || "ap-south-1";
  const userPoolId = (import.meta.env.VITE_COGNITO_USER_POOL_ID as string | undefined)?.trim() || "";
  const appClientId = (import.meta.env.VITE_COGNITO_APP_CLIENT_ID as string | undefined)?.trim() || "";
  const domain = (import.meta.env.VITE_COGNITO_DOMAIN as string | undefined)?.trim() || "";
  if (!userPoolId || !appClientId) return null;
  return { region, userPoolId, appClientId, domain };
}

export function isAuthConfigured(): boolean {
  return getCognitoConfig() !== null;
}