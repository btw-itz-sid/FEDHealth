import { CanActivate, ExecutionContext, Injectable, ForbiddenException, NotFoundException } from '@nestjs/common';

export interface ResearchActor { id: string; role: string; hospitalId?: string | null }

/** A role grants a capability; hospital membership determines its data boundary. */
export function hospitalScope(actor: ResearchActor): string | undefined {
  if (actor.role === 'admin') return undefined;
  if (actor.role !== 'researcher' || !actor.hospitalId) {
    throw new ForbiddenException('An administrator must assign your research account to a hospital first');
  }
  return actor.hospitalId;
}

export function assertHospitalAccess(record: { hospitalId?: string | null }, actor: ResearchActor) {
  const scope = hospitalScope(actor);
  if (scope && record.hospitalId !== scope) throw new NotFoundException('Research record not found');
}

@Injectable()
export class ResearchWorkspaceGuard implements CanActivate {
  canActivate(context: ExecutionContext): boolean {
    hospitalScope(context.switchToHttp().getRequest().user);
    return true;
  }
}
