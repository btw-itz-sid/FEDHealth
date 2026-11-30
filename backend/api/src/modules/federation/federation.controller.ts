import { Body, Controller, Get, Headers, Param, ParseUUIDPipe, Post, Req, UseGuards } from '@nestjs/common';
import { Throttle } from '@nestjs/throttler';
import { Request } from 'express';
import { JwtAuthGuard } from '../auth/guards/jwt-auth.guard';
import { Roles, RolesGuard } from '../auth/guards/roles.guard';
import { UserRole } from '../users/entities/user.entity';
import { ResearchActor, ResearchWorkspaceGuard } from '../../config/research-access';
import { FederationService } from './federation.service';
import { CreateFederationDto, SubmitEvaluationDto, SubmitUpdateDto } from './federation.dto';

@Controller('federations')
@UseGuards(JwtAuthGuard, RolesGuard, ResearchWorkspaceGuard)
@Roles(UserRole.ADMIN, UserRole.RESEARCHER)
export class FederationController {
  constructor(private readonly service: FederationService) {}
  @Get() list(@Req() req: Request) { return this.service.list(req.user as ResearchActor); }
  @Get(':id') get(@Param('id', ParseUUIDPipe) id: string, @Req() req: Request) { return this.service.get(id, req.user as ResearchActor); }
  @Post() @Roles(UserRole.ADMIN)
  create(@Body() dto: CreateFederationDto, @Req() req: Request) { return this.service.create(dto, req.user as ResearchActor); }
  @Post(':id/cancel') @Roles(UserRole.ADMIN)
  cancel(@Param('id', ParseUUIDPipe) id: string, @Req() req: Request) { return this.service.cancel(id, req.user as ResearchActor); }
  @Post(':id/register') @Roles(UserRole.ADMIN)
  register(@Param('id', ParseUUIDPipe) id: string, @Req() req: Request) { return this.service.register(id, req.user as ResearchActor); }
}

// Client credentials grant access to one participant in one expiring session;
// they are deliberately separate from browser sessions and user JWTs.
@Controller('federation-clients')
@Throttle({ default: { limit: 240, ttl: 60000 } })
export class FederationClientController {
  constructor(private readonly service: FederationService) {}
  private token(header?: string) { return header?.startsWith('Bearer ') ? header.slice(7) : ''; }
  @Get(':id/task') task(@Param('id', ParseUUIDPipe) id: string, @Headers('authorization') header?: string) {
    return this.service.task(id, this.token(header));
  }
  @Post(':id/updates') update(@Param('id', ParseUUIDPipe) id: string, @Body() dto: SubmitUpdateDto, @Headers('authorization') header?: string) {
    return this.service.submit(id, this.token(header), dto);
  }
  @Post(':id/evaluation') evaluate(@Param('id', ParseUUIDPipe) id: string, @Body() dto: SubmitEvaluationDto, @Headers('authorization') header?: string) {
    return this.service.evaluate(id, this.token(header), dto);
  }
}
