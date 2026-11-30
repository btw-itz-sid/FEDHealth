import { Controller, Get, Patch, Param, Body, Query, UseGuards, Req, ParseUUIDPipe } from '@nestjs/common';
import { ApiTags, ApiOperation, ApiCookieAuth, ApiQuery } from '@nestjs/swagger';
import { UsersService } from './users.service';
import { JwtAuthGuard } from '../auth/guards/jwt-auth.guard';
import { RolesGuard, Roles } from '../auth/guards/roles.guard';
import { UserRole } from './entities/user.entity';
import { IsEnum, IsUUID, ValidateIf } from 'class-validator';
import { Request } from 'express';

class UpdateRoleDto {
  @IsEnum(UserRole)
  role: UserRole;
}

class AssignHospitalDto {
  @ValidateIf((_object, value) => value !== null)
  @IsUUID()
  hospitalId: string | null;
}

@ApiTags('Admin')
@Controller('users')
@UseGuards(JwtAuthGuard, RolesGuard)
@ApiCookieAuth()
export class UsersController {
  constructor(private readonly usersService: UsersService) {}

  @Patch(':id/hospital')
  @Roles(UserRole.ADMIN)
  assignHospital(@Param('id', ParseUUIDPipe) id: string, @Body() dto: AssignHospitalDto, @Req() req: Request) {
    return this.usersService.assignHospital(id, dto.hospitalId, (req.user as any).id);
  }

  @Get()
  @Roles(UserRole.ADMIN)
  @ApiOperation({ summary: 'List all users (admin only)' })
  @ApiQuery({ name: 'page', required: false })
  @ApiQuery({ name: 'limit', required: false })
  @ApiQuery({ name: 'role', required: false, enum: UserRole })
  async findAll(
    @Query('page') page?: number,
    @Query('limit') limit?: number,
    @Query('role') role?: UserRole,
  ) {
    return this.usersService.findAll({ page, limit, role });
  }

  @Patch(':id/role')
  @Roles(UserRole.ADMIN)
  @ApiOperation({ summary: 'Update user role (admin only)' })
  async updateRole(
    @Param('id', ParseUUIDPipe) id: string,
    @Body() dto: UpdateRoleDto,
    @Req() req: Request,
  ) {
    return this.usersService.updateRole(id, dto.role, (req.user as any).id);
  }

  @Patch(':id/deactivate')
  @Roles(UserRole.ADMIN)
  @ApiOperation({ summary: 'Deactivate user account (admin only)' })
  async deactivate(@Param('id', ParseUUIDPipe) id: string, @Req() req: Request) {
    return this.usersService.deactivate(id, (req.user as any).id);
  }

  @Patch(':id/reactivate')
  @Roles(UserRole.ADMIN)
  @ApiOperation({ summary: 'Reactivate user account (admin only)' })
  async reactivate(@Param('id', ParseUUIDPipe) id: string, @Req() req: Request) {
    return this.usersService.reactivate(id, (req.user as any).id);
  }
}
